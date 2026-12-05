# AI Arcade web app: the Nuxt 4 page (sign-in, game picker and the three game screens), port 3100.
# Built and run on 5 December 2026 (Docker Engine 29.10.1, Docker Desktop 4.101 on Windows 11): the image is 469 MB,
# and the service passed its health check and a smoke test inside the whole system (README.md, state table).
#
# Build context: web (see docker-compose.yml), plus one named context, `gateway_rules`, which is the folder
# gateway/app/rules. The sign-up form imports the gateway's common-password list
# (app/utils/passwordRules.ts reads ../../../gateway/app/rules/common_passwords.txt), so the build stage keeps the
# repository's layout: the app in /src/web and that one file in /src/gateway/app/rules. Compose passes the named
# context by itself; to build by hand from the repository root:
#   docker build --build-context gateway_rules=gateway/app/rules -t ai-arcade-web web
#
# Two stages: the first installs every package from package-lock.json and builds the app; the second holds only the
# built server (.output, which includes everything under public/, the 3D assets too) and runs it as a plain user.
# The Node version is the one the app is developed on (26, the current long-term-support line; Nuxt 4.7 needs
# 22.22, 24.15 or 26 and newer).

# ---------- stage 1: install and build ----------
FROM node:26-slim AS build

ENV NUXT_TELEMETRY_DISABLED=1 \
    CI=true

WORKDIR /src/web

COPY --from=gateway_rules common_passwords.txt /src/gateway/app/rules/common_passwords.txt

# The whole app is copied before the install because the package's postinstall step (`nuxt prepare`) reads
# nuxt.config.ts. .dockerignore keeps node_modules, earlier builds, tests and the development servers out.
COPY . .
RUN npm ci
RUN npm run build

# ---------- stage 2: run ----------
FROM node:26-slim

# HOST and PORT are read by the built server. The gateway's address (NUXT_GATEWAY_URL) is set where the container
# is started (docker-compose.yml), because it depends on the network the container joins.
ENV NODE_ENV=production \
    NUXT_TELEMETRY_DISABLED=1 \
    HOST=0.0.0.0 \
    PORT=3100

WORKDIR /srv/web

COPY --from=build --chown=node:node /src/web/.output ./.output

# `node` is the plain user (uid 1000) that the official image provides; the server writes no files.
USER node

EXPOSE 3100
# Healthy means the server answers HTTP at all (any status); a refused connection or a timeout means it does not.
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
  CMD ["node", "-e", "fetch('http://127.0.0.1:' + (process.env.PORT || '3100') + '/', { redirect: 'manual', signal: AbortSignal.timeout(4000) }).then(() => process.exit(0), () => process.exit(1))"]

CMD ["node", ".output/server/index.mjs"]
