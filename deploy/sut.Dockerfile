# Binary is cross-compiled on the host (ADR-0002); no build stage runs in the VM.
# Alpine rather than distroless: like most production images it has a shell,
# which some host-level faults (e.g. filling a volume) need via `docker exec`.
FROM alpine:3.20
ARG TARGETARCH
COPY sut-linux-${TARGETARCH} /sut
USER 65532:65532
ENTRYPOINT ["/sut"]
