# SpecGuard backtest: encode/httpx

Replayed past PRs against the approved spec as of each PR's base · head `e347fb5e93` · tests not run (spec engine only) · median 1.45s per PR

> Spec: this repo had no committed SpecGuard spec, so each base was scanned and **every extracted rule approved** (stricter than a human review, which would reject some rules as noise).

| PRs | Replayed | Would have blocked | Sent to review | Passed | Errors |
|---|---|---|---|---|---|
| Later reverted | 3 | **1/3 (33%)** | 2/3 (67%) | 0 | 0 |
| Never reverted (control) | 20 | **6/20 (30%)** | 8/20 (40%) | 6 | 0 |

Block rate on reverted PRs vs ordinary PRs: **1/3 (33%)** vs **6/20 (30%)**. The control rate is the cost: how often normal work would have needed a spec owner's approval.

## Later reverted

| PR | Verdict | Findings | Reverted by |
|---|---|---|---|
| [`4cbf13ec`](https://github.com/encode/httpx/commit/4cbf13ece2e584b45b935df0a0c670e1863c4569) Raise `TypeError` on invalid query params. (#2523) | 🟠 review | at_risk 21 | [`bddd774c`](https://github.com/encode/httpx/commit/bddd774ce065f3442c1f46af1db5b85b1bfb7613) Revert "Raise `TypeError` on invalid query params. |
| [`939f3ce7`](https://github.com/encode/httpx/commit/939f3ce7ce43d11f3a9829dabaa292b3a906b56d) Add content-length header for empty bytestream (#866) | 🟠 review | at_risk 1 | [`631ba976`](https://github.com/encode/httpx/commit/631ba97635262fc72556a1638bac42cc843fe2ea) Revert "Add content-length header for empty bytest |
| [`71cbde8b`](https://github.com/encode/httpx/commit/71cbde8ba4cab32dd96ccb91e9db20216587fae9) Use Python 3.8 asyncio.Stream where possible (#369) | ⛔ blocked | at_risk 59, removed 1 | [`86a0eb02`](https://github.com/encode/httpx/commit/86a0eb0268bdc4beeb90d8136546233cd8401b0e) Revert "Use Python 3.8 asyncio.Stream where possib |

<details><summary>Why (approved rule → what the PR changed it to)</summary>

**[`4cbf13ec`](https://github.com/encode/httpx/commit/4cbf13ece2e584b45b935df0a0c670e1863c4569) Raise `TypeError` on invalid query params. (#2523)**
- at_risk `httpx/_utils.py`: `When `value is False`: return 'false'`
- at_risk `httpx/_utils.py`: `When `value is None`: return ''`
- at_risk `httpx/_utils.py`: `When `value is True`: return 'true'`
- at_risk `httpx/_transports/asgi.py`: `Requires `isinstance(request.stream, AsyncByteStream)` (assert)`
- at_risk `httpx/_transports/asgi.py`: `Requires `not response_started` (assert)`

**[`939f3ce7`](https://github.com/encode/httpx/commit/939f3ce7ce43d11f3a9829dabaa292b3a906b56d) Add content-length header for empty bytestream (#866)**
- at_risk `httpx/_models.py`: `When `stream is not None`: self.stream = stream`

**[`71cbde8b`](https://github.com/encode/httpx/commit/71cbde8ba4cab32dd96ccb91e9db20216587fae9) Use Python 3.8 asyncio.Stream where possible (#369)**
- removed `httpx/concurrency/asyncio.py`: `Rejects when `not hasattr(loop, 'start_tls')`: raises NotImplementedError 'asyncio.AbstractEventLoop.start_tls() is only available in Python 3.7+'`
- at_risk `httpx/models.py`: `Requires `hasattr(data, '__iter__')` (assert)`
- at_risk `httpx/models.py`: `When `data is None or isinstance(data, dict)`: content, content_type = self.encode_data(data, files, json); self.is_streaming = False; self.content = content`
- at_risk `httpx/concurrency/trio.py`: `When `ssl_context is not None`: stream = trio.SSLStream(stream, ssl_context, server_hostname=hostname)`
- at_risk `httpx/models.py`: `When `content is None or isinstance(content, bytes)`: self.is_closed = True; self.is_stream_consumed = True; self._raw_content = content or b''`

</details>

## Never reverted (control)

| PR | Verdict | Findings | Reverted by |
|---|---|---|---|
| [`12be5c44`](https://github.com/encode/httpx/commit/12be5c44caa7a34bfe19f82eace5150ddeba2612) add socks5h proxy support (#3178) | ⛔ blocked | at_risk 6, violation 3 |  |
| [`89599a95`](https://github.com/encode/httpx/commit/89599a9541af14bcf906fc4ed58ccbdf403802ba) Fix `verify=False`, `cert=...` case. (#3442) | ⛔ blocked | at_risk 8, violation 1 |  |
| [`e9cabc8e`](https://github.com/encode/httpx/commit/e9cabc8e1deb6548c5c5e2f453e343d39a2a5321) made dependencies on certifi and httpcore only load when required (#33 | 🟠 review | at_risk 27 |  |
| [`26d48e06`](https://github.com/encode/httpx/commit/26d48e0634e6ee9cdc0533996db289ce4b430177) Version 0.28.1 (#3445) | ✅ pass | — |  |
| [`1805ee0d`](https://github.com/encode/httpx/commit/1805ee0d22f96e2b29f0500dd3076e10020004bf) Graceful upgrade path for 0.28. (#3394) | ⛔ blocked | at_risk 58, removed 2 |  |
| [`66225539`](https://github.com/encode/httpx/commit/66225539796d819b5114ead2fd5e4d61865ab708) Cleanup `Request` method parameter. (#3378) | 🟠 review | at_risk 1 |  |
| [`336204f0`](https://github.com/encode/httpx/commit/336204f0121a9aefdebac5cacd81f912bafe8057) Display proxy protocol scheme on error (#3571) | 🟠 review | at_risk 3 |  |
| [`80960fa3`](https://github.com/encode/httpx/commit/80960fa31918d7663c3f4c3ad61661cf0e80628f) Version 0.28.0. (#3419) | ⛔ blocked | at_risk 58, violation 2, removed 1 |  |
| [`2ea2286d`](https://github.com/encode/httpx/commit/2ea2286db4da3ba6d318e617ac03217225e9f962) Import ssl on demand (#3401) | ✅ pass | — |  |
| [`ae1b9f66`](https://github.com/encode/httpx/commit/ae1b9f66238f75ced3ced5e4485408435de10768) Expose `FunctionAuth` in `__all__` (#3699) | ✅ pass | — |  |
| [`7b19cd5f`](https://github.com/encode/httpx/commit/7b19cd5f4b749064c6452892a5e58a3758da1d1b) Move utility functions from _utils.py to _client.py (#3389) | 🟠 review | at_risk 2, moved 1 |  |
| [`364697ef`](https://github.com/encode/httpx/commit/364697efcafe39290358745da8be451a40a3eab2) Upgrade Python formatter ruff (#3651) | ✅ pass | — |  |
| [`41597adf`](https://github.com/encode/httpx/commit/41597adffa9d34171a63f7511fc0f702558dd08c) Move remaining utility functions from _utils.py to _models.py  (#3387) | 🟠 review | at_risk 4, moved 1 |  |
| [`c894c553`](https://github.com/encode/httpx/commit/c894c553dbbc6ecc25843d9ea8159a1e826f01d3) Release 0.29 (#3871) | ✅ pass | — |  |
| [`47f4a96f`](https://github.com/encode/httpx/commit/47f4a96ffaaaa07dca1614409549b5d7a6e7af49) Handle empty zstd responses (#3412) | 🟠 review | at_risk 50 |  |
| [`a33c8785`](https://github.com/encode/httpx/commit/a33c87852b8a0dddc65e5f739af1e0a6fca4b91f) Fix `extensions` type annotation. (#3380) | 🟠 review | at_risk 2 |  |
| [`6212e8fa`](https://github.com/encode/httpx/commit/6212e8fa3bf90154b891c7721f6d29737caac861) Move utility functions from _utils.py to _multipart.py (#3388) | ⛔ blocked | at_risk 7, moved 1, violation 1 |  |
| [`c34809e8`](https://github.com/encode/httpx/commit/c34809e815221374e8b334fc39a21063daac921e) Version 1.0 (#3832) | ✅ pass | — |  |
| [`83a85189`](https://github.com/encode/httpx/commit/83a85189c79708b732d04e7b906e388fb0fbde94) Move normalize header functions from _utils.py to _models.py (#3382) | ⛔ blocked | moved 1, removed 1 |  |
| [`ce7e14da`](https://github.com/encode/httpx/commit/ce7e14da27abba6574be9b3ea7cd5990556a9343) Error on verify as str. (#3418) | 🟠 review | at_risk 8 |  |

<details><summary>Why (approved rule → what the PR changed it to)</summary>

**[`12be5c44`](https://github.com/encode/httpx/commit/12be5c44caa7a34bfe19f82eace5150ddeba2612) add socks5h proxy support (#3178)**
- violation `httpx/_transports/default.py`: `When `proxy.url.scheme == 'socks5'`: self._pool = httpcore.SOCKSProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, port=proxy.ur` → `When `proxy.url.scheme in ('socks5', 'socks5h')`: self._pool = httpcore.SOCKSProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, `
- violation `httpx/_config.py`: `Rejects when `url.scheme not in ('http', 'https', 'socks5')`: raises ValueError` → `Rejects when `url.scheme not in ('http', 'https', 'socks5', 'socks5h')`: raises ValueError`
- violation `httpx/_transports/default.py`: `When `proxy.url.scheme == 'socks5'`: self._pool = httpcore.AsyncSOCKSProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, port=pro` → `When `proxy.url.scheme in ('socks5', 'socks5h')`: self._pool = httpcore.AsyncSOCKSProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_h`
- at_risk `httpx/_transports/default.py`: `When `proxy is None`: self._pool = httpcore.ConnectionPool(ssl_context=ssl_context, max_connections=limits.max_connections, max_keepalive_connections=limits.max`
- at_risk `httpx/_transports/default.py`: `When `proxy.url.scheme in ('http', 'https')`: self._pool = httpcore.HTTPProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, port=`

**[`89599a95`](https://github.com/encode/httpx/commit/89599a9541af14bcf906fc4ed58ccbdf403802ba) Fix `verify=False`, `cert=...` case. (#3442)**
- violation `httpx/_config.py`: `When `verify is False`: ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ssl_context.check_hostname = False; ssl_context.verify_mode = ssl.CERT_NONE; retu` → `When `verify is False`: ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE`
- at_risk `httpx/_config.py`: `Rejects when `isinstance(verify, str)`: error '`verify=<str>` is deprecated. Use `verify=ssl.create_default_context(cafile=...)` or `verify=ssl.create_default_c`
- at_risk `httpx/_config.py`: `Rejects when `cert`: error '`cert=...` is deprecated. Use `verify=<ssl_context>` instead,with `.load_cert_chain()` to configure the certificate chain.'`
- at_risk `httpx/_transports/default.py`: `When `proxy is None`: self._pool = httpcore.ConnectionPool(ssl_context=ssl_context, max_connections=limits.max_connections, max_keepalive_connections=limits.max`
- at_risk `httpx/_transports/default.py`: `When `proxy.url.scheme in ('socks5', 'socks5h')`: self._pool = httpcore.SOCKSProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, `

**[`e9cabc8e`](https://github.com/encode/httpx/commit/e9cabc8e1deb6548c5c5e2f453e343d39a2a5321) made dependencies on certifi and httpcore only load when required (#3377)**
- at_risk `httpx/_transports/default.py`: `When `proxy is None`: self._pool = httpcore.ConnectionPool(ssl_context=ssl_context, max_connections=limits.max_connections, max_keepalive_connections=limits.max`
- at_risk `httpx/_transports/default.py`: `When `proxy.url.scheme == 'socks5'`: self._pool = httpcore.SOCKSProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, port=proxy.ur`
- at_risk `httpx/_transports/default.py`: `When `proxy.url.scheme in ('http', 'https')`: self._pool = httpcore.HTTPProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, port=`
- at_risk `httpx/_transports/default.py`: `Requires `isinstance(resp.stream, typing.AsyncIterable)` (assert)`
- at_risk `httpx/_transports/default.py`: `Requires `isinstance(resp.stream, typing.Iterable)` (assert)`

**[`1805ee0d`](https://github.com/encode/httpx/commit/1805ee0d22f96e2b29f0500dd3076e10020004bf) Graceful upgrade path for 0.28. (#3394)**
- removed `httpx/_transports/default.py`: `When `verify is not None or cert is not None`: ssl_context = create_ssl_context(verify, cert)`
- removed `httpx/_transports/default.py`: `When `verify is not None or cert is not None`: ssl_context = create_ssl_context(verify, cert)`
- at_risk `httpx/_client.py`: `When `transport is not None`: return transport`
- at_risk `httpx/_transports/default.py`: `When `proxy is None`: self._pool = httpcore.ConnectionPool(ssl_context=ssl_context, max_connections=limits.max_connections, max_keepalive_connections=limits.max`
- at_risk `httpx/_transports/default.py`: `When `proxy.url.scheme in ('socks5', 'socks5h')`: self._pool = httpcore.SOCKSProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, `

**[`66225539`](https://github.com/encode/httpx/commit/66225539796d819b5114ead2fd5e4d61865ab708) Cleanup `Request` method parameter. (#3378)**
- at_risk `httpx/_models.py`: `When `stream is None`: content_type = self.headers.get('content-type'); headers, stream = encode_request(content=content, data=data, files=files, json=json, bou`

**[`336204f0`](https://github.com/encode/httpx/commit/336204f0121a9aefdebac5cacd81f912bafe8057) Display proxy protocol scheme on error (#3571)**
- at_risk `httpx/_transports/default.py`: `When `proxy is None`: self._pool = httpcore.AsyncConnectionPool(ssl_context=ssl_context, max_connections=limits.max_connections, max_keepalive_connections=limit`
- at_risk `httpx/_transports/default.py`: `When `proxy.url.scheme in ('http', 'https')`: self._pool = httpcore.AsyncHTTPProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, `
- at_risk `httpx/_transports/default.py`: `When `proxy.url.scheme in ('socks5', 'socks5h')`: self._pool = httpcore.AsyncSOCKSProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_h`

**[`80960fa3`](https://github.com/encode/httpx/commit/80960fa31918d7663c3f4c3ad61661cf0e80628f) Version 0.28.0. (#3419)**
- violation `httpx/_config.py`: `When `verify is True`: return ssl.create_default_context(cafile=certifi.where())` → `When `verify is False`: ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ssl_context.check_hostname = False; ssl_context.verify_mode = ssl.CERT_NONE; retu`
- violation `httpx/_config.py`: `Rejects when `isinstance(verify, str)`: raises RuntimeError` → `Rejects when `isinstance(verify, str)`: error '`verify=<str>` is deprecated. Use `verify=ssl.create_default_context(cafile=...)` or `verify=ssl.create_default_c`
- removed `httpx/_config.py`: `When `verify is False`: ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ssl_context.check_hostname = False; ssl_context.verify_mode = ssl.CERT_NONE; retu`
- at_risk `httpx/_client.py`: `When `transport is not None`: return transport`
- at_risk `httpx/_transports/default.py`: `When `proxy is None`: self._pool = httpcore.ConnectionPool(ssl_context=ssl_context, max_connections=limits.max_connections, max_keepalive_connections=limits.max`

**[`7b19cd5f`](https://github.com/encode/httpx/commit/7b19cd5f4b749064c6452892a5e58a3758da1d1b) Move utility functions from _utils.py to _client.py (#3389)**
- at_risk `httpx/_client.py`: `Rejects when `len(history) > self.max_redirects`: raises TooManyRedirects 'Exceeded maximum allowed redirects.'`
- at_risk `httpx/_client.py`: `Rejects when `len(history) > self.max_redirects`: raises TooManyRedirects 'Exceeded maximum allowed redirects.'`

**[`41597adf`](https://github.com/encode/httpx/commit/41597adffa9d34171a63f7511fc0f702558dd08c) Move remaining utility functions from _utils.py to _models.py  (#3387)**
- at_risk `httpx/_models.py`: `When `self.encoding != 'ascii'`: encoding_str = f', encoding={self.encoding!r}'`
- at_risk `httpx/_models.py`: `When `content_type is None`: return None`
- at_risk `httpx/_models.py`: `When `header is None`: return {}`
- at_risk `httpx/_models.py`: `Rejects when `hasattr(self, '_text')`: raises ValueError 'Setting encoding after `text` has been accessed is not allowed.'`

**[`47f4a96f`](https://github.com/encode/httpx/commit/47f4a96ffaaaa07dca1614409549b5d7a6e7af49) Handle empty zstd responses (#3412)**
- at_risk `httpx/_decoders.py`: `Rejects when `zstandard is None`: raises ImportError "Using 'ZStandardDecoder', ...Make sure to install httpx using `pip install httpx[zstd]`."`
- at_risk `httpx/_decoders.py`: `Rejects when `not self.decompressor.eof`: raises DecodingError 'Zstandard data is incomplete'`
- at_risk `httpx/_decoders.py`: `Requires `zstandard is not None` (assert)`
- at_risk `httpx/_urls.py`: `Rejects when `key not in allowed`: raises TypeError`
- at_risk `httpx/_urlparse.py`: `When `'username' in kwargs or 'password' in kwargs`: username = quote(kwargs.pop('username', '') or '', safe=USERNAME_SAFE); password = quote(kwargs.pop('passwo`

**[`a33c8785`](https://github.com/encode/httpx/commit/a33c87852b8a0dddc65e5f739af1e0a6fca4b91f) Fix `extensions` type annotation. (#3380)**
- at_risk `httpx/_models.py`: `When `stream is None`: headers, stream = encode_response(content, text, html, json); self.stream = stream`
- at_risk `httpx/_models.py`: `When `stream is None`: content_type = self.headers.get('content-type'); headers, stream = encode_request(content=content, data=data, files=files, json=json, bou`

**[`6212e8fa`](https://github.com/encode/httpx/commit/6212e8fa3bf90154b891c7721f6d29737caac861) Move utility functions from _utils.py to _multipart.py (#3388)**
- violation `httpx/_multipart.py`: `When `content_type is None`: content_type = guess_content_type(filename)` → `When `content_type is None`: content_type = _guess_content_type(filename)`
- at_risk `httpx/_multipart.py`: `Rejects when `isinstance(fileobj, io.TextIOBase)`: raises TypeError 'Multipart file uploads must be opened in binary mode, not text mode.'`
- at_risk `httpx/_multipart.py`: `Rejects when `isinstance(fileobj, io.StringIO)`: raises TypeError "Multipart file uploads require 'io.BytesIO', not 'io.StringIO'."`
- at_risk `httpx/_multipart.py`: `When `len(value) == 3`: filename, fileobj, content_type = value`
- at_risk `httpx/_multipart.py`: `When `content_type is not None and (not has_content_type_header)`: headers['Content-Type'] = content_type`

**[`83a85189`](https://github.com/encode/httpx/commit/83a85189c79708b732d04e7b906e388fb0fbde94) Move normalize header functions from _utils.py to _models.py (#3382)**
- removed `httpx/_models.py`: `When `headers is None`: self._list = []`

**[`ce7e14da`](https://github.com/encode/httpx/commit/ce7e14da27abba6574be9b3ea7cd5990556a9343) Error on verify as str. (#3418)**
- at_risk `httpx/_config.py`: `When `verify is False`: ssl_context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT); ssl_context.check_hostname = False; ssl_context.verify_mode = ssl.CERT_NONE; retu`
- at_risk `httpx/_config.py`: `When `verify is True`: return ssl.create_default_context(cafile=certifi.where())`
- at_risk `httpx/_transports/default.py`: `When `proxy is None`: self._pool = httpcore.ConnectionPool(ssl_context=ssl_context, max_connections=limits.max_connections, max_keepalive_connections=limits.max`
- at_risk `httpx/_transports/default.py`: `When `proxy.url.scheme in ('socks5', 'socks5h')`: self._pool = httpcore.SOCKSProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, `
- at_risk `httpx/_transports/default.py`: `When `proxy.url.scheme in ('http', 'https')`: self._pool = httpcore.HTTPProxy(proxy_url=httpcore.URL(scheme=proxy.url.raw_scheme, host=proxy.url.raw_host, port=`

</details>
