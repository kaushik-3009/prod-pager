# Third-party dependencies and attribution

This is an offline inventory for the Pager source tree, not a complete license
compliance determination. Pager's own code is under the [MIT license](../LICENSE).
The intended release consists of the project source repository, sanitized HTML,
documentation and raw evidence. Installation uses the source checkout; the Python
wheel alone does not include the lab's Compose files or runbooks. No third-party
Python wheels, prebuilt Go executable or OCI
image are currently planned for redistribution. Versions below are from `uv.lock`
and `sut/go.mod`; installed dependencies vary by platform and build. Retain the original copyright,
license and NOTICE files of each dependency when distributing it. The authoritative
component license is the text included with that component, including any notices
for code bundled inside binary wheels or container images.

## Python runtime dependencies

The project declares these direct dependencies in `pyproject.toml`. Source links
lead to the upstream projects; license identifiers are from the installed
`.venv` distribution metadata and license files.

| Package and locked version | License | Source and license information |
|---|---|---|
| psycopg 3.3.8 and psycopg-binary 3.3.8 | LGPL-3.0-only | [Psycopg source](https://github.com/psycopg/psycopg); [LGPL 3.0](https://www.gnu.org/licenses/lgpl-3.0.html) |
| redis (redis-py) 8.1.0 | MIT | [redis-py](https://github.com/redis/redis-py) |
| cryptography 50.0.2 | Apache-2.0 OR BSD-3-Clause | [pyca/cryptography](https://github.com/pyca/cryptography) |
| anthropic 2.7.0 | Apache-2.0 | [Anthropic Python SDK](https://github.com/anthropics/anthropic-sdk-python); installed wheel also carries `LICENSE-MIT` for included material |
| langgraph 1.2.20 | MIT | [LangGraph](https://github.com/langchain-ai/langgraph) |
| langgraph-checkpoint-sqlite 3.1.3 | MIT | [LangGraph checkpoint-sqlite](https://github.com/langchain-ai/langgraph/tree/main/libs/checkpoint-sqlite) |
| pydantic 2.14.3 | MIT | [Pydantic](https://github.com/pydantic/pydantic) |
| httpx 0.28.1 | BSD-3-Clause | [HTTPX](https://github.com/encode/httpx) |

The runtime closure below includes transitive dependencies. Examples requiring
particular attention include certifi (MPL-2.0), orjson (MPL-2.0 AND (Apache-2.0 OR MIT)),
and ormsgpack (Apache-2.0 OR MIT), as well as native libraries and Rust crates
bundled in wheels. Their own distributed license and notice files apply; this
short table is not a complete transitive inventory. Review the resolved wheel
set for each release platform, including conditional dependencies in `uv.lock`.
A normal project wheel declares dependencies; it does not by itself vendor every
wheel in the lock.

The Linux `psycopg-binary` wheel inspected locally includes a `libpq` shared
library and other native libraries including OpenSSL, Kerberos and LDAP-related
libraries. PostgreSQL's [license](https://www.postgresql.org/about/licence/)
applies to libpq; it is distinct from Psycopg's LGPL. The wheel's package-level
LGPL notice is not a complete accounting of its bundled libraries. For a
redistributed binary, review the actual wheel's bundled library licenses and
notices, provide the LGPL/GPL texts and required source/modification notices,
and satisfy the LGPL conditions applicable to the particular distribution,
including allowing replacement or modification of the library as required.
See the [LGPL 3.0 text](https://www.gnu.org/licenses/lgpl-3.0.html), especially
sections 2, 4 and 5, for the actual conditions. No conclusion about a particular
distribution's compliance is asserted here.

### Installed Python runtime closure

This table is the locally installed closure on Linux/Python 3.12, resolved from
`pagerbench` runtime requirements (including `psycopg[binary]`) using installed
metadata and environment markers. It excludes the `dev` extra. Names and versions
are cross-referenced to `uv.lock`; other platforms may select additional packages.
License values are the installed `License-Expression`, `License` field or
license classifier, in that order; project links lead to upstream metadata and
license information. They are not an inventory of every license inside a wheel.
`sqlite-vec` metadata lists both MIT and Apache 2.0 in its license field without
an SPDX expression or installed license file; its applicable terms need upstream review.

| Package/source | Installed version | Installed metadata |
|---|---|---|
| [aiosqlite](https://pypi.org/project/aiosqlite/) | 0.22.1 | MIT License |
| [annotated-types](https://github.com/annotated-types/annotated-types) | 0.8.0 | MIT |
| [anthropic](https://github.com/anthropics/anthropic-sdk-python) | 2.7.0 | Apache-2.0 |
| [anyio](https://pypi.org/project/anyio/) | 4.16.0 | MIT |
| [certifi](https://github.com/certifi/python-certifi) | 2026.10.23 | MPL-2.0 |
| [cffi](https://pypi.org/project/cffi/) | 2.1.1 | MIT-0 |
| [charset-normalizer](https://github.com/jawah/charset_normalizer) | 3.5.2 | MIT |
| [cryptography](https://github.com/pyca/cryptography) | 50.0.2 | Apache-2.0 OR BSD-3-Clause |
| [distro](https://pypi.org/project/distro/) | 1.9.0 | Apache License, Version 2.0 |
| [docstring-parser](https://github.com/rr-/docstring_parser) | 0.18.0 | MIT |
| [h11](https://pypi.org/project/h11/) | 0.16.0 | MIT |
| [httpcore](https://www.encode.io/httpcore/) | 1.0.9 | BSD-3-Clause |
| [httpcore2](https://github.com/pydantic/httpx2) | 2.16.0 | BSD-3-Clause |
| [httpx](https://github.com/encode/httpx) | 0.28.1 | BSD-3-Clause |
| [httpx2](https://github.com/pydantic/httpx2) | 2.16.0 | BSD-3-Clause |
| [idna](https://github.com/kjd/idna) | 3.20 | BSD-3-Clause |
| [jiter](https://pypi.org/project/jiter/) | 0.19.0 | MIT |
| [jsonpatch](https://github.com/stefankoegl/python-json-patch.git) | 1.45 | BSD-3-Clause |
| [jsonpointer](https://pypi.org/project/jsonpointer/) | 3.10 | Modified BSD License |
| [langchain-core](https://docs.langchain.com/) | 1.7.7 | MIT |
| [langchain-protocol](https://github.com/langchain-ai/agent-protocol/tree/main/streaming) | 0.0.21 | MIT |
| [langgraph](https://docs.langchain.com/oss/python/langgraph/overview) | 1.2.20 | MIT |
| [langgraph-checkpoint](https://github.com/langchain-ai/langgraph/tree/main/libs/checkpoint) | 4.3.1 | MIT |
| [langgraph-checkpoint-sqlite](https://github.com/langchain-ai/langgraph/tree/main/libs/checkpoint-sqlite) | 3.1.3 | MIT |
| [langgraph-prebuilt](https://github.com/langchain-ai/langgraph/tree/main/libs/prebuilt) | 1.1.1 | MIT |
| [langgraph-sdk](https://github.com/langchain-ai/langgraph/tree/main/libs/sdk-py) | 0.4.14 | MIT |
| [langsmith](https://github.com/langchain-ai/langsmith-python) | 0.14.17 | MIT |
| [opentelemetry-api](https://github.com/open-telemetry/opentelemetry-python/tree/main/opentelemetry-api) | 1.45.2 | Apache-2.0 |
| [orjson](https://github.com/ijl/orjson) | 3.13.0 | MPL-2.0 AND (Apache-2.0 OR MIT) |
| [ormsgpack](https://github.com/ormsgpack/ormsgpack) | 1.13.1 | Apache-2.0 OR MIT |
| [packaging](https://github.com/pypa/packaging) | 26.3 | Apache-2.0 OR BSD-2-Clause |
| [psycopg](https://psycopg.org/) | 3.3.8 | LGPL-3.0-only |
| [psycopg-binary](https://psycopg.org/) | 3.3.8 | LGPL-3.0-only |
| [pycparser](https://github.com/eliben/pycparser) | 3.12 | BSD-3-Clause |
| [pydantic](https://github.com/pydantic/pydantic) | 2.14.3 | MIT |
| [pydantic-core](https://github.com/pydantic) | 2.50.4 | MIT |
| [pyyaml](https://pypi.org/project/pyyaml/) | 6.0.3 | MIT |
| [redis](https://github.com/redis/redis-py) | 8.1.0 | MIT |
| [requests](https://github.com/psf/requests) | 2.34.2 | Apache-2.0 |
| [requests-toolbelt](https://github.com/requests/toolbelt) | 1.0.0 | Apache 2.0 |
| [sniffio](https://github.com/python-trio/sniffio) | 1.3.1 | MIT OR Apache-2.0 |
| [sqlite-vec](https://pypi.org/project/sqlite-vec/) | 0.1.9 | MIT License, Apache License, Version 2.0 |
| [tenacity](https://github.com/jd/tenacity) | 9.2.1 | Apache-2.0 |
| [truststore](https://github.com/sethmlarson/truststore) | 0.10.5 | MIT |
| [typing-extensions](https://github.com/python/typing_extensions) | 4.16.0 | PSF-2.0 |
| [typing-inspection](https://github.com/pydantic/typing-inspection) | 0.4.5 | MIT |
| [urllib3](https://github.com/urllib3/urllib3) | 2.8.0 | MIT |
| [uuid-utils](https://github.com/aminalaee/uuid-utils) | 0.19.0 | BSD-3-Clause |
| [websockets](https://github.com/python-websockets/websockets) | 17.4 | BSD-3-Clause |
| [xxhash](https://pypi.org/project/xxhash/) | 4.1.0 | BSD-2-Clause |
| [zstandard](https://github.com/indygreg/python-zstandard) | 0.25.0 | BSD-3-Clause |

## Go SUT

The SUT binary is built from `sut/go.mod` and `sut/go.sum`; its direct module
versions are recorded there. Direct dependency families and their locally
inspected module licenses include:

| Component | License | Source |
|---|---|---|
| otelpgx v0.13.0 | Apache-2.0 | [exaring/otelpgx](https://github.com/exaring/otelpgx) |
| pgx/v5 v5.12.0 | MIT | [jackc/pgx](https://github.com/jackc/pgx) |
| Prometheus client_golang v1.25.0 | Apache-2.0 | [prometheus/client_golang](https://github.com/prometheus/client_golang) |
| go-redis/v9 and redisotel/v9 v9.23.0 | BSD-2-Clause; retain each module's license in the distributed source | [redis/go-redis](https://github.com/redis/go-redis) |
| OpenTelemetry Go SDK, exporters and instrumentation | Apache-2.0; inspect each module's notices | [opentelemetry-go](https://github.com/open-telemetry/opentelemetry-go), [contrib](https://github.com/open-telemetry/opentelemetry-go-contrib) |

Indirect Go modules are listed separately in `sut/go.mod` and `sut/go.sum`.
These modules describe a locally built SUT; a prebuilt SUT binary is not a
planned release artifact. If binary distribution is later proposed, review the
actual linked module set and retain applicable notices.

### Cached Go module license files

The following inventory covers direct and indirect modules listed in `sut/go.mod`
in the local module cache. Filenames indicate files present at the module root;
`NOTICE` files are listed independently of `LICENSE`. This is not a claim that
all modules are linked into a particular binary, and nested third-party notices
may also apply. Module paths provide upstream source locators.

| Module/source | Version | Root license and notice files |
|---|---|---|
| `github.com/exaring/otelpgx` | `v0.13.0` | LICENSE |
| `github.com/jackc/pgx/v5` | `v5.12.0` | LICENSE |
| `github.com/prometheus/client_golang` | `v1.25.0` | LICENSE, NOTICE |
| `github.com/redis/go-redis/extra/redisotel/v9` | `v9.23.0` | LICENSE |
| `github.com/redis/go-redis/v9` | `v9.23.0` | LICENSE |
| `go.opentelemetry.io/contrib/bridges/otelslog` | `v0.21.0` | LICENSE |
| `go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp` | `v0.72.0` | LICENSE |
| `go.opentelemetry.io/otel` | `v1.47.0` | LICENSE |
| `go.opentelemetry.io/otel/exporters/otlp/otlplog/otlploghttp` | `v0.23.0` | LICENSE |
| `go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp` | `v1.47.0` | LICENSE |
| `go.opentelemetry.io/otel/sdk` | `v1.47.0` | LICENSE |
| `go.opentelemetry.io/otel/sdk/log` | `v1.47.0` | LICENSE |
| `go.opentelemetry.io/otel/trace` | `v1.47.0` | LICENSE |
| `github.com/beorn7/perks` | `v1.0.1` | LICENSE |
| `github.com/cenkalti/backoff/v5` | `v5.0.3` | LICENSE |
| `github.com/cespare/xxhash/v2` | `v2.3.0` | LICENSE.txt |
| `github.com/felixge/httpsnoop` | `v1.1.0` | LICENSE.txt |
| `github.com/go-logr/logr` | `v1.4.4` | LICENSE |
| `github.com/go-logr/stdr` | `v1.2.2` | LICENSE |
| `github.com/google/uuid` | `v1.6.0` | LICENSE |
| `github.com/grpc-ecosystem/grpc-gateway/v2` | `v2.30.0` | LICENSE |
| `github.com/jackc/pgpassfile` | `v1.0.0` | LICENSE |
| `github.com/jackc/pgservicefile` | `v0.0.0-20240606120523-5a60cdf6a761` | LICENSE |
| `github.com/jackc/puddle/v2` | `v2.2.3` | LICENSE |
| `github.com/kylelemons/godebug` | `v1.1.0` | LICENSE |
| `github.com/munnerz/goautoneg` | `v0.0.0-20191010083416-a7dc8b61c822` | LICENSE |
| `github.com/prometheus/client_model` | `v0.6.3` | LICENSE, NOTICE |
| `github.com/prometheus/common` | `v0.72.0` | LICENSE, NOTICE |
| `github.com/prometheus/procfs` | `v0.22.0` | LICENSE, NOTICE |
| `github.com/redis/go-redis/extra/rediscmd/v9` | `v9.23.0` | LICENSE |
| `go.opentelemetry.io/auto/sdk` | `v1.2.1` | LICENSE |
| `go.opentelemetry.io/otel/exporters/otlp/otlptrace` | `v1.47.0` | LICENSE |
| `go.opentelemetry.io/otel/log` | `v1.47.0` | LICENSE |
| `go.opentelemetry.io/otel/metric` | `v1.47.0` | LICENSE |
| `go.opentelemetry.io/proto/otlp` | `v1.11.0` | LICENSE |
| `go.uber.org/atomic` | `v1.12.0` | LICENSE.txt |
| `golang.org/x/net` | `v0.60.0` | LICENSE |
| `golang.org/x/sync` | `v0.23.0` | LICENSE |
| `golang.org/x/sys` | `v0.48.0` | LICENSE |
| `golang.org/x/text` | `v0.42.0` | LICENSE |
| `google.golang.org/genproto/googleapis/api` | `v0.0.0-20260928230214-8a89bd6388cc` | LICENSE |
| `google.golang.org/genproto/googleapis/rpc` | `v0.0.0-20260928230214-8a89bd6388cc` | LICENSE |
| `google.golang.org/grpc` | `v1.83.2` | LICENSE, NOTICE.txt |
| `google.golang.org/protobuf` | `v1.36.12` | LICENSE |

## Build tools, service images and site

The optional Python `dev` extra contains pytest, Ruff, mypy, types-redis and
markdown-it-py. `markdown-it-py` is used to build the static site; its installed
license files include notices for markdown-it. GitHub Actions, Go, k6, promtool,
security scanners and container build tools are development or operational tools,
not Python runtime dependencies. Their separate licenses apply when distributed.

The lab uses separately obtained images for PostgreSQL, Redis, Prometheus,
Alertmanager, Blackbox Exporter, Loki, Tempo and optional Grafana; see
`deploy/compose.yaml` for configured versions. The SUT image uses Alpine and
the optional static site image uses nginx-unprivileged on Alpine, pinned in the
respective Dockerfiles. Images contain their own packages and license files;
review the actual image and its upstream terms, including the applicable Redis
server version, before redistribution. The site Dockerfile's `apk upgrade` can
change the installed Alpine package set at build time, so the base digest alone
does not identify every package in a built image.

The site HTML, CSS and JavaScript are local project files. The inspected styles
request locally installed or system font families (including an Inter fallback)
and do not bundle a font or fetch one from a CDN. Repository links are navigation
links, not bundled remote scripts. Site content includes generated synthetic lab
case data; its inclusion is separate from third-party software licensing.

## Release follow-up

This inventory covers the installed runtime closure on this Linux/Python
environment and the modules listed in the checked-in Go module file. It does not
cover every conditional platform dependency, native wheel component, or image
package. Those artifact-specific reviews become relevant if third-party wheels,
a SUT binary, or images are later distributed; they are not part of the current
source/site release scope. Confirm the project source/site itself includes the
required attributions and review its generated artifacts before release. This
notice is not a legal opinion or a compliance certification.
