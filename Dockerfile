FROM golang:alpine AS build

COPY . /go/src/github.com/gvalkov/tailon/
RUN apk add --no-cache --upgrade git
RUN <<EOF
set -xue
cd /go/src/github.com/gvalkov/tailon
go mod download
go generate .
CGO_ENABLED=0 go build -ldflags="-s -w"
EOF


FROM alpine:3.25

# The default commands need the GNU versions of grep, sed and awk.
RUN apk add --no-cache gawk grep sed

WORKDIR /tailon
COPY --from=build /go/src/github.com/gvalkov/tailon/tailon /usr/local/bin/tailon
CMD        ["--help"]
ENTRYPOINT ["/usr/local/bin/tailon"]
EXPOSE 8080
