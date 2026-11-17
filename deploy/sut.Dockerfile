# Binary is cross-compiled on the host (ADR-0001); no build stage runs in the VM.
# Alpine rather than distroless: like most production images it has a shell,
# which some host-level faults (e.g. filling a volume) need via `docker exec`.
FROM alpine:3.24@sha256:f59abe656b692d901e184be3445e084786602108599d2a51d229c0f5a48c71bf
ARG TARGETARCH
COPY sut-linux-${TARGETARCH} /sut
USER 65532:65532
ENTRYPOINT ["/sut"]
