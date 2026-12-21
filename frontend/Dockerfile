# The SPA image: the Vite build served by unprivileged nginx on 8080, which also proxies /api/shop/ and /api/paymock/
# to the compose services and the panel endpoints under /panel/api/ with the server keys (nginx/default.conf.template).
# No secrets at build time: neither the bundle nor the image holds a key; the panel keys come from the container's
# environment at start (SHOP_PANEL_KEY, PAYMOCK_MERCHANT_API_KEY), and without them nginx does not start.
#   docker build -t payrecon-frontend frontend

ARG NODE_IMAGE=node:22-alpine
ARG NGINX_IMAGE=nginxinc/nginx-unprivileged:1.30.5-alpine

FROM ${NODE_IMAGE} AS build
WORKDIR /app
# Manifests first: the dependency layer is rebuilt only when the lock changes.
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

# Runs as the image's own non-root user (uid 101).
FROM ${NGINX_IMAGE}
# The entrypoint renders /etc/nginx/templates/*.template into conf.d at start; only the two panel keys are substituted.
ENV NGINX_ENVSUBST_FILTER="^(SHOP_PANEL_KEY|PAYMOCK_MERCHANT_API_KEY)$"
COPY nginx/default.conf.template /etc/nginx/templates/default.conf.template
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
