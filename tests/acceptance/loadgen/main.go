// Command loadgen drives one burst of the load ladder (D-0042, D-0044): the HTTP loop of the profile only.
//
// Python prepares the customers and checks the outcome (python -m load); this binary takes the users of the burst as
// JSON on stdin and answers with the samples, the operations and the top-ups paid by card as JSON on stdout.
//
// The loop of a user: top up 100.00 -> confirm the operator's payment by card -> place an order of 80.00 -> pay it ->
// read the account. An operation is one step; each HTTP attempt is a sample. A 503 with a code of the contract (busy,
// overloaded, operator_unavailable) is repeated after Retry-After (else 1 s) with the same key and the same order,
// until it passes or its 30 s run out — then the operation is abandoned. Anything else not expected is unexpected.
package main

import (
	"bytes"
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net"
	"net/http"
	"os"
	"strconv"
	"sync"
	"syscall"
	"time"
)

const (
	requestTimeout    = 30 * time.Second
	operationDeadline = 30 * time.Second
	defaultRetryAfter = time.Second
	topUpAmount       = "100.00"
	successCard       = "4242424242424242"

	topUp   = "POST /top-ups"
	confirm = "POST /payments/{id}/confirm"
	place   = "POST /orders"
	pay     = "POST /orders/{id}/pay"
	account = "GET /account"

	outcomeOK          = "ok"
	insufficientFunds  = "insufficient_funds"
	resultDone         = "done"
	resultAbandoned    = "abandoned"
	resultUnexpected   = "unexpected"
	unavailable        = 503
	paymentConflict    = "payment_status_conflict"
	paymentSucceeded   = "succeeded"
	idempotencyKeyName = "Idempotency-Key"
)

var retried = map[string]bool{"busy": true, "overloaded": true, "operator_unavailable": true}

type userIn struct {
	CustomerID    string `json:"customer_id"`
	Authorization string `json:"authorization"`
	Hot           bool   `json:"hot"`
}

type input struct {
	ShopURL     string   `json:"shop_url"`
	PaymockURL  string   `json:"paymock_url"`
	ProductID   string   `json:"product_id"`
	DurationS   float64  `json:"duration_s"`
	StartDelayS float64  `json:"start_delay_s"`
	Users       []userIn `json:"users"`
}

type sample struct {
	Endpoint  string  `json:"endpoint"`
	StartedS  float64 `json:"started_s"`
	ElapsedMs float64 `json:"elapsed_ms"`
	Status    *int    `json:"status"`
	Outcome   string  `json:"outcome"`
	Hot       bool    `json:"hot"`
}

type operation struct {
	Endpoint string `json:"endpoint"`
	Result   string `json:"result"`
	Attempts int    `json:"attempts"`
	Hot      bool   `json:"hot"`
}

type output struct {
	Samples    []sample            `json:"samples"`
	Operations []operation         `json:"operations"`
	Confirmed  map[string][]string `json:"confirmed"`
	CPUS       float64             `json:"cpu_s"`
	WallS      float64             `json:"wall_s"`
}

type answer struct {
	status int
	body   map[string]any
	header http.Header
}

// accept tells the outcome of an answer the step expects, or "" when it does not expect it.
type accept func(a answer, attempt int) string

func expect(status int) accept {
	return func(a answer, _ int) string {
		if a.status == status {
			return outcomeOK
		}
		return ""
	}
}

// acceptPay: paid, or refused for the balance — the top-up's webhook may not have come yet; counted apart.
func acceptPay(a answer, _ int) string {
	if a.status == http.StatusOK {
		return outcomeOK
	}
	if a.status == http.StatusUnprocessableEntity && code(a.body) == insufficientFunds {
		return insufficientFunds
	}
	return ""
}

// acceptConfirm: succeeded; on a repeat, a payment already succeeded by the attempt the client saw refused.
func acceptConfirm(a answer, attempt int) string {
	if a.status == http.StatusOK && a.body["status"] == paymentSucceeded {
		return outcomeOK
	}
	if attempt > 1 && a.status == http.StatusConflict && code(a.body) == paymentConflict {
		if extra, ok := a.body["extra"].(map[string]any); ok && extra["status"] == paymentSucceeded {
			return outcomeOK
		}
	}
	return ""
}

func code(body map[string]any) string {
	if value, ok := body["code"].(string); ok {
		return value
	}
	return ""
}

func retryAfter(h http.Header) time.Duration {
	seconds, err := strconv.ParseFloat(h.Get("Retry-After"), 64)
	if err != nil || seconds < 0 {
		return defaultRetryAfter
	}
	return time.Duration(seconds * float64(time.Second))
}

func newKey() string {
	var b [16]byte
	if _, err := rand.Read(b[:]); err != nil {
		panic(err)
	}
	b[6] = b[6]&0x0f | 0x40
	b[8] = b[8]&0x3f | 0x80
	return fmt.Sprintf("%x-%x-%x-%x-%x", b[0:4], b[4:6], b[6:8], b[8:10], b[10:16])
}

type user struct {
	in         *input
	client     *http.Client
	customer   userIn
	origin     time.Time
	samples    []sample
	operations []operation
	confirmed  []string
}

func (u *user) send(method, url string, headers map[string]string, payload any) (answer, error) {
	var body io.Reader
	if payload != nil {
		raw, err := json.Marshal(payload)
		if err != nil {
			return answer{}, err
		}
		body = bytes.NewReader(raw)
	}
	request, err := http.NewRequest(method, url, body)
	if err != nil {
		return answer{}, err
	}
	if payload != nil {
		request.Header.Set("Content-Type", "application/json")
	}
	for name, value := range headers {
		request.Header.Set(name, value)
	}
	response, err := u.client.Do(request)
	if err != nil {
		return answer{}, err
	}
	defer response.Body.Close()
	raw, err := io.ReadAll(response.Body)
	if err != nil {
		return answer{}, err
	}
	parsed := map[string]any{}
	_ = json.Unmarshal(raw, &parsed) // a body that is not an object leaves it empty: the status still tells
	return answer{status: response.StatusCode, body: parsed, header: response.Header}, nil
}

func transportOutcome(err error) string {
	var netErr net.Error
	if errors.As(err, &netErr) && netErr.Timeout() {
		return "unexpected timeout"
	}
	return "unexpected transport error"
}

// operation repeats the request through 503s of the contract until it passes or the deadline; the passed answer.
func (u *user) operation(
	endpoint, method, url string, headers map[string]string, payload any, ok accept,
) (answer, bool) {
	deadline := time.Now().Add(operationDeadline)
	for attempt := 1; ; attempt++ {
		started := time.Now()
		a, err := u.send(method, url, headers, payload)
		elapsed := float64(time.Since(started).Microseconds()) / 1000
		at := started.Sub(u.origin).Seconds()
		if err != nil {
			u.samples = append(u.samples, sample{endpoint, at, elapsed, nil, transportOutcome(err), u.customer.Hot})
			u.operations = append(u.operations, operation{endpoint, resultUnexpected, attempt, u.customer.Hot})
			return answer{}, false
		}
		status := a.status
		if outcome := ok(a, attempt); outcome != "" {
			u.samples = append(u.samples, sample{endpoint, at, elapsed, &status, outcome, u.customer.Hot})
			u.operations = append(u.operations, operation{endpoint, resultDone, attempt, u.customer.Hot})
			return a, true
		}
		c := code(a.body)
		if status == unavailable && retried[c] {
			u.samples = append(u.samples, sample{endpoint, at, elapsed, &status, c, u.customer.Hot})
			pause := retryAfter(a.header)
			if time.Now().Add(pause).After(deadline) {
				u.operations = append(u.operations, operation{endpoint, resultAbandoned, attempt, u.customer.Hot})
				return answer{}, false
			}
			time.Sleep(pause)
			continue
		}
		if c == "" {
			c = "None"
		}
		outcome := fmt.Sprintf("unexpected %d %s", status, c)
		u.samples = append(u.samples, sample{endpoint, at, elapsed, &status, outcome, u.customer.Hot})
		u.operations = append(u.operations, operation{endpoint, resultUnexpected, attempt, u.customer.Hot})
		return answer{}, false
	}
}

func (u *user) cycle() {
	shop, paymock := u.in.ShopURL, u.in.PaymockURL
	auth := map[string]string{"Authorization": u.customer.Authorization}
	keyed := map[string]string{"Authorization": u.customer.Authorization, idempotencyKeyName: newKey()}
	created, ok := u.operation(topUp, http.MethodPost, shop+"/v1/top-ups", keyed,
		map[string]string{"amount": topUpAmount}, expect(http.StatusCreated))
	if !ok {
		return
	}
	paymentID, _ := created.body["payment_id"].(string)
	secret, _ := created.body["client_secret"].(string)
	topUpID, _ := created.body["id"].(string)
	card := map[string]any{"number": successCard, "exp_month": 12, "exp_year": time.Now().Year() + 1, "cvc": "123"}
	if _, ok := u.operation(confirm, http.MethodPost, paymock+"/v1/payments/"+paymentID+"/confirm", nil,
		map[string]any{"client_secret": secret, "card": card}, acceptConfirm); !ok {
		return
	}
	u.confirmed = append(u.confirmed, topUpID)
	placed, ok := u.operation(place, http.MethodPost, shop+"/v1/orders", auth,
		map[string]string{"product_id": u.in.ProductID}, expect(http.StatusCreated))
	if !ok {
		return
	}
	orderID, _ := placed.body["id"].(string)
	if _, ok := u.operation(pay, http.MethodPost, shop+"/v1/orders/"+orderID+"/pay", auth, nil, acceptPay); !ok {
		return
	}
	u.operation(account, http.MethodGet, shop+"/v1/account", auth, nil, expect(http.StatusOK))
}

func cpuSeconds() float64 {
	var usage syscall.Rusage
	if err := syscall.Getrusage(syscall.RUSAGE_SELF, &usage); err != nil {
		return 0
	}
	return float64(usage.Utime.Nano()+usage.Stime.Nano()) / 1e9
}

func run() error {
	var in input
	if err := json.NewDecoder(os.Stdin).Decode(&in); err != nil {
		return fmt.Errorf("read the burst from stdin: %w", err)
	}
	if len(in.Users) == 0 || in.DurationS <= 0 {
		return errors.New("the burst needs users and a positive duration")
	}
	transport := &http.Transport{
		MaxIdleConns:        2 * len(in.Users),
		MaxIdleConnsPerHost: len(in.Users),
		IdleConnTimeout:     90 * time.Second,
		DisableCompression:  true,
	}
	client := &http.Client{Transport: transport, Timeout: requestTimeout}
	time.Sleep(time.Duration(in.StartDelayS * float64(time.Second)))
	origin := time.Now()
	deadline := origin.Add(time.Duration(in.DurationS * float64(time.Second)))
	cpuStarted := cpuSeconds()

	users := make([]*user, len(in.Users))
	var group sync.WaitGroup
	for i, customer := range in.Users {
		users[i] = &user{in: &in, client: client, customer: customer, origin: origin}
		group.Add(1)
		go func(u *user) {
			defer group.Done()
			for time.Now().Before(deadline) {
				u.cycle()
			}
		}(users[i])
	}
	group.Wait()

	out := output{Confirmed: map[string][]string{}, WallS: time.Since(origin).Seconds()}
	out.CPUS = cpuSeconds() - cpuStarted
	for _, u := range users {
		out.Samples = append(out.Samples, u.samples...)
		out.Operations = append(out.Operations, u.operations...)
		out.Confirmed[u.customer.CustomerID] = append(out.Confirmed[u.customer.CustomerID], u.confirmed...)
	}
	return json.NewEncoder(os.Stdout).Encode(out)
}

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "loadgen:", err)
		os.Exit(1)
	}
}
