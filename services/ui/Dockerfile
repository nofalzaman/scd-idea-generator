FROM node:24-slim@sha256:873f586f3794f52281bd039bf02c048a0be08fde619338f9941bad1eb6b34530 AS build
WORKDIR /app/services/ui
COPY services/ui/package*.json ./
RUN npm ci
COPY services/ui/ ./
COPY schemas/ /app/schemas/
RUN npm run generate:check && npm run build

FROM nginxinc/nginx-unprivileged:stable-alpine@sha256:f5116ed4606f3eb015dd4a8e28cb9b351476dc0ad4bc6e9f93b19cec130cdf03
ARG VCS_REF
LABEL org.opencontainers.image.revision=$VCS_REF
USER root
RUN apk del nginx-module-geoip nginx-module-image-filter nginx-module-njs nginx-module-xslt \
    && apk add --no-cache 'nginx>=1.30.8' \
    && apk upgrade --no-cache
COPY services/ui/nginx.conf /etc/nginx/nginx.conf
COPY --from=build /app/services/ui/dist/ /usr/share/nginx/html/
USER 101:101
EXPOSE 8080
ENTRYPOINT ["nginx", "-g", "daemon off;"]
