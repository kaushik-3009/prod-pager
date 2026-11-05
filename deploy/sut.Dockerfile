# Binary is cross-compiled on the host (ADR-0002); no build stage runs in the VM.
FROM gcr.io/distroless/static-debian12:nonroot
ARG TARGETARCH
COPY sut-linux-${TARGETARCH} /sut
USER nonroot:nonroot
ENTRYPOINT ["/sut"]
