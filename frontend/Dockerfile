FROM node:24-bookworm-slim AS build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.28-alpine

ENV LAVA_BACKEND_HOST=lava-backend \
    LAVA_BACKEND_PORT=8000 \
    NGINX_ENVSUBST_FILTER="^LAVA_"

COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY docker-entrypoint.d/19-lava-resolver.envsh /docker-entrypoint.d/19-lava-resolver.envsh
RUN chmod +x /docker-entrypoint.d/19-lava-resolver.envsh
COPY --from=build /app/dist/ /usr/share/nginx/html/

EXPOSE 8080
