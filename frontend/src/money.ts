// Money arrives as decimal strings ("80.00"). Never compute with them on the client: Number() is for display only.
const formatters = new Map<string, Intl.NumberFormat>()

export function formatMoney(amount: string, currency: string = 'USD'): string {
  let formatter = formatters.get(currency)
  if (formatter === undefined) {
    formatter = new Intl.NumberFormat('ru-RU', { style: 'currency', currency })
    formatters.set(currency, formatter)
  }
  const value = Number(amount)
  return Number.isFinite(value) ? formatter.format(value) : `${amount} ${currency}`
}
