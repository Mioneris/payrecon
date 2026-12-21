# The SPA image: the Vite build served by unprivileged nginx on 8080, which also proxies /api/shop/ and /api/paymock/
# to the compose services (nginx.conf). No secrets at build time: the bundle holds no merchant key.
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
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 8080
