# SpecGuard backtest: encode/starlette

Replayed past PRs against the approved spec as of each PR's base · head `3b1f01ec1e` · tests not run (spec engine only) · median 2.34s per PR

> Spec: this repo had no committed SpecGuard spec, so each base was scanned and **every extracted rule approved** (stricter than a human review, which would reject some rules as noise).

| PRs | Replayed | Would have blocked | Sent to review | Passed | Errors |
|---|---|---|---|---|---|
| Later reverted | 4 | **1/4 (25%)** | 3/4 (75%) | 0 | 0 |
| Never reverted (control) | 20 | **4/20 (20%)** | 11/20 (55%) | 5 | 0 |

Block rate on reverted PRs vs ordinary PRs: **1/4 (25%)** vs **4/20 (20%)**. The control rate is the cost: how often normal work would have needed a spec owner's approval.

## Later reverted

| PR | Verdict | Findings | Reverted by |
|---|---|---|---|
| [`7936e86f`](https://github.com/encode/starlette/commit/7936e86f0a0eb7494aee8a1094b0ccda31c67a72) Add support for ASGI `pathsend` extension (#2435) | 🟠 review | at_risk 1 | [`67f473d4`](https://github.com/encode/starlette/commit/67f473d4a3a25e821ab2f30da88b54854ae41e86) Revert "Add support for ASGI `pathsend` extension" |
| [`483849a4`](https://github.com/encode/starlette/commit/483849a466a2bfc121f5a367339e1aa3ed20344b) Turn `scope["client"]` to `None` on `TestClient` (#2377) | 🟠 review | at_risk 7 | [`39dccd91`](https://github.com/encode/starlette/commit/39dccd911251dfa886775493ed6cefcb15549bc2) Revert "Turn `scope["client"]` to `None` on `TestC |
| [`da6461b2`](https://github.com/encode/starlette/commit/da6461b239cde16ee9709b7d266c2529c26239d7) Support lifespan state (#2060) | 🟠 review | at_risk 19 | [`cc20c860`](https://github.com/encode/starlette/commit/cc20c8606ede3123a6ab67bf28b8522b1e8aac52) Deprecate `on_startup` and `on_shutdown` events (# |
| [`d3dccdc4`](https://github.com/encode/starlette/commit/d3dccdc477652b6de5a7b6b14a2bf3fa2f94be2c) Allow staticfiles to follow symlinks outside directory (#1377) | ⛔ blocked | at_risk 9, violation 2 | [`edeba9c7`](https://github.com/encode/starlette/commit/edeba9c70e33f651199132c60e0a4e5905b5bcda) Revert "Allow staticfiles to follow symlinks outsi |

<details><summary>Why (approved rule → what the PR changed it to)</summary>

**[`7936e86f`](https://github.com/encode/starlette/commit/7936e86f0a0eb7494aee8a1094b0ccda31c67a72) Add support for ASGI `pathsend` extension (#2435)**
- at_risk `starlette/responses.py`: `Rejects when `not stat.S_ISREG(mode)`: raises RuntimeError`

**[`483849a4`](https://github.com/encode/starlette/commit/483849a466a2bfc121f5a367339e1aa3ed20344b) Turn `scope["client"]` to `None` on `TestClient` (#2377)**
- at_risk `starlette/testclient.py`: `Rejects when `scheme in {'ws', 'wss'}`: raises _Upgrade`
- at_risk `starlette/testclient.py`: `When `':' in netloc`: host, port_string = netloc.split(':', 1); port = int(port_string)`
- at_risk `starlette/testclient.py`: `Requires `response_started` (assert)`
- at_risk `starlette/testclient.py`: `When `template is not None`: response.template = template; response.context = context`
- at_risk `starlette/testclient.py`: `When `'host' in request.headers`: headers = []`

**[`da6461b2`](https://github.com/encode/starlette/commit/da6461b239cde16ee9709b7d266c2529c26239d7) Support lifespan state (#2060)**
- at_risk `starlette/testclient.py`: `Rejects when `scheme in {'ws', 'wss'}`: raises _Upgrade`
- at_risk `starlette/testclient.py`: `When `':' in netloc`: host, port_string = netloc.split(':', 1); port = int(port_string)`
- at_risk `starlette/testclient.py`: `Requires `response_started` (assert)`
- at_risk `starlette/testclient.py`: `When `template is not None`: response.template = template; response.context = context`
- at_risk `starlette/testclient.py`: `When `'host' in request.headers`: headers = []`

**[`d3dccdc4`](https://github.com/encode/starlette/commit/d3dccdc477652b6de5a7b6b14a2bf3fa2f94be2c) Allow staticfiles to follow symlinks outside directory (#1377)**
- violation `starlette/staticfiles.py`: `Rejects when `check_dir and directory is not None and (not os.path.isdir(directory))`: raises RuntimeError` → `Rejects when `check_dir and directory is not None and (not Path(directory).is_dir())`: raises RuntimeError`
- violation `starlette/staticfiles.py`: `Requires `os.path.isdir(package_directory)` (assert)` → `Requires `package_directory.is_dir()` (assert)`
- at_risk `starlette/staticfiles.py`: `Rejects when `stat_result and stat.S_ISREG(stat_result.st_mode)`: returns HTTP 404`
- at_risk `starlette/staticfiles.py`: `Requires `spec is not None` (assert)`
- at_risk `starlette/staticfiles.py`: `Requires `spec.origin is not None` (assert)`

</details>

## Never reverted (control)

| PR | Verdict | Findings | Reverted by |
|---|---|---|---|
| [`b2e8750b`](https://github.com/encode/starlette/commit/b2e8750b4aaa183553d32a61cf553bef8d406465) Bracket IPv6 hostnames in `URL.replace()` (#3617) | 🟠 review | at_risk 42 |  |
| [`750dc33e`](https://github.com/encode/starlette/commit/750dc33efe2a3076fc6a69235b02a331c467bc09) Preserve all `Vary` headers in `MutableHeaders.add_vary_header` (#3675 | ⛔ blocked | at_risk 5, removed 1 |  |
| [`8aa828ce`](https://github.com/encode/starlette/commit/8aa828ceaff764a2e57932fb42fdf105a47c4c83) Version 1.10.0 (#3728) | ✅ pass | — |  |
| [`7b2948fe`](https://github.com/encode/starlette/commit/7b2948fe7b7fff28bb018607d54cd4dfa518910e) Version 1.8.0 (#3660) | ✅ pass | — |  |
| [`48e657ab`](https://github.com/encode/starlette/commit/48e657ab0cd17f2cea3c944995f4dce91e4f9c39) Resolve multipart charset before parsing fields (#3618) | 🟠 review | at_risk 7 |  |
| [`6b8b6126`](https://github.com/encode/starlette/commit/6b8b6126b87333e584fabbf15a880628d540ac48) Finalize URL-encoded form parsing at stream exhaustion (#3599) | 🟠 review | at_risk 4 |  |
| [`dc20b216`](https://github.com/encode/starlette/commit/dc20b216f065af3a487722141da9a29dcac388d1) Ignore `Range` on non-GET/HEAD requests in `FileResponse` (#3679) | ⛔ blocked | at_risk 4, violation 1 |  |
| [`1840c9dd`](https://github.com/encode/starlette/commit/1840c9dd3bda5bd0beb5a26b2a7bc797a0f91a2a) Version 1.9.0 (#3676) | ✅ pass | — |  |
| [`ff5b4df5`](https://github.com/encode/starlette/commit/ff5b4df55ac4ac625582ecc446c850200c91ae64) Close `Request.stream()` generators with `aclosing` (#3628) | 🟠 review | at_risk 12 |  |
| [`3bc0e619`](https://github.com/encode/starlette/commit/3bc0e6190d13f280bea822bce957c2903043aa30) Use byte length for typed `memoryview` streaming chunks (#3772) | 🟠 review | at_risk 1 |  |
| [`8ec9638f`](https://github.com/encode/starlette/commit/8ec9638ffc211b4561366ce634a4770acf26695c) Strip only matching outer quotes from `Config` env file values (#3720) | ⛔ blocked | at_risk 4, violation 1 |  |
| [`41144325`](https://github.com/encode/starlette/commit/41144325474acf3c4c2e3187ea896815f962bef4) Default omitted `http.response.start` headers in middlewares (#3721) | 🟠 review | at_risk 10 |  |
| [`dc5a2675`](https://github.com/encode/starlette/commit/dc5a267571fb7acde15c2b0b0be7e3ed935bd9aa) Annotate `Response.media_type` as `str / None` (#3768) | ✅ pass | — |  |
| [`fb3e8181`](https://github.com/encode/starlette/commit/fb3e818178da3e0c52fda3d28f87995009cae7f0) Compare remaining `Match` members by identity in routing (#3722) | 🟠 review | at_risk 47 |  |
| [`a579222b`](https://github.com/encode/starlette/commit/a579222b161e5407cd311c32648ed7c845bda4a4) Include `HEAD` in the `Allow` header of `HTTPEndpoint` 405 responses ( | 🟠 review | at_risk 9 |  |
| [`0a15da39`](https://github.com/encode/starlette/commit/0a15da395d13e8eb6ecadeb6f4928d7d7c493fc8) Include allowed methods in StaticFiles 405 responses (#3640) | 🟠 review | at_risk 6 |  |
| [`6beaa2e3`](https://github.com/encode/starlette/commit/6beaa2e39d3381e1d7ddb89d4cc7cbb8c7ac0961) Preserve response trailers through GZipMiddleware (#3565) | ⛔ blocked | at_risk 7, violation 1 |  |
| [`5b544ced`](https://github.com/encode/starlette/commit/5b544ced7345d8b2315419ecaded4b52bffe6b76) Send response start immediately when GZipMiddleware cannot compress (# | 🟠 review | at_risk 3 |  |
| [`d7731e02`](https://github.com/encode/starlette/commit/d7731e02c1eb2aaf40870d7cbec6b433330fc411) Compare `FormData` with repeated uploads without raising `TypeError` ( | ✅ pass | — |  |
| [`7cb2f09c`](https://github.com/encode/starlette/commit/7cb2f09c1858ea1400afbd355a900ce14d720533) Mark sessions as accessed when popping existing keys (#3186) | 🟠 review | at_risk 48 |  |

<details><summary>Why (approved rule → what the PR changed it to)</summary>

**[`b2e8750b`](https://github.com/encode/starlette/commit/b2e8750b4aaa183553d32a61cf553bef8d406465) Bracket IPv6 hostnames in `URL.replace()` (#3617)**
- at_risk `starlette/datastructures.py`: `When `username is not None`: userpass = username; netloc = f'{userpass}@{netloc}'`
- at_risk `starlette/datastructures.py`: `When `hostname is None`: netloc = self.netloc; _, _, hostname = netloc.rpartition('@')`
- at_risk `starlette/datastructures.py`: `When `port is not None`: netloc += f':{port}'`
- at_risk `starlette/datastructures.py`: `When `'username' in kwargs or 'password' in kwargs or 'hostname' in kwargs or ('port' in kwargs)`: hostname = kwargs.pop('hostname', None); port = kwargs.pop('p`
- at_risk `starlette/datastructures.py`: `When `password is not None`: userpass += f':{password}'`

**[`750dc33e`](https://github.com/encode/starlette/commit/750dc33efe2a3076fc6a69235b02a331c467bc09) Preserve all `Vary` headers in `MutableHeaders.add_vary_header` (#3675)**
- removed `starlette/datastructures.py`: `When `existing is not None`: vary = ', '.join([existing, vary])`
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.start'`: self.initial_message = message; headers = Headers(raw=self.initial_message['headers']); self.content_encoding_set `
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.body' and (not self.started)`: self.started = True; body = message.get('body', b''); more_body = message.get('more_body', F`
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.body'`: body = message.get('body', b''); more_body = message.get('more_body', False); message['body'] = await self.apply_co`
- at_risk `starlette/middleware/sessions.py`: `When `message['type'] == 'http.response.start'`: session = scope['session']; headers = MutableHeaders(scope=message)`

**[`48e657ab`](https://github.com/encode/starlette/commit/48e657ab0cd17f2cea3c944995f4dce91e4f9c39) Resolve multipart charset before parsing fields (#3618)**
- at_risk `starlette/formparsers.py`: `Requires `part.file` (assert)`
- at_risk `starlette/formparsers.py`: `Rejects when `isinstance(exc, FormParserError)`: raises MultiPartException 'Invalid multipart data.'`
- at_risk `starlette/formparsers.py`: `Requires `part.file` (assert)`
- at_risk `starlette/requests.py`: `When `self._form is None`: content_type_header = self.headers.get('Content-Type'); content_type, _ = parse_options_header(content_type_header)`
- at_risk `starlette/requests.py`: `Rejects when `'app' in self.scope`: raises HTTPException 400`

**[`6b8b6126`](https://github.com/encode/starlette/commit/6b8b6126b87333e584fabbf15a880628d540ac48) Finalize URL-encoded form parsing at stream exhaustion (#3599)**
- at_risk `starlette/requests.py`: `When `self._form is None`: content_type_header = self.headers.get('Content-Type'); content_type, _ = parse_options_header(content_type_header)`
- at_risk `starlette/requests.py`: `Rejects when `'app' in self.scope`: raises HTTPException 400`
- at_risk `starlette/requests.py`: `Requires `parse_options_header is not None` (assert)`
- at_risk `starlette/requests.py`: `Rejects when `'app' in self.scope`: raises HTTPException 400`

**[`dc20b216`](https://github.com/encode/starlette/commit/dc20b216f065af3a487722141da9a29dcac388d1) Ignore `Range` on non-GET/HEAD requests in `FileResponse` (#3679)**
- violation `starlette/responses.py`: `When `self.status_code != 200 or http_range is None or (http_if_range is not None and (not self._should_use_range(http_if_range)))`: send_file = partial(self._h` → `When `self.status_code != 200 or http_range is None or (scope_type == 'http' and scope['method'].upper() not in ('GET', 'HEAD')) or (http_if_range is not None a`
- at_risk `starlette/responses.py`: `When `scope_type == 'websocket'`: send = self._wrap_websocket_denial_send(send)`
- at_risk `starlette/responses.py`: `When `len(ranges) == 1`: start, end = ranges[0]; send_file = partial(self._handle_single_range, send, start, end, stat_result.st_size, send_header_only); send_p`
- at_risk `starlette/responses.py`: `When `len(ranges) == 0`: send_file = partial(self._handle_simple, send, send_header_only, send_pathsend)`
- at_risk `starlette/responses.py`: `Rejects when `not stat.S_ISREG(mode)`: raises RuntimeError`

**[`ff5b4df5`](https://github.com/encode/starlette/commit/ff5b4df55ac4ac625582ecc446c850200c91ae64) Close `Request.stream()` generators with `aclosing` (#3628)**
- at_risk `starlette/middleware/base.py`: `Rejects when `msg['type'] != 'http.disconnect'`: raises RuntimeError`
- at_risk `starlette/middleware/base.py`: `When `getattr(self, '_body', None) is not None`: self._wrapped_rcv_consumed = True; return {'type': 'http.request', 'body': self._body, 'more_body': False}`
- at_risk `starlette/requests.py`: `When `self._form is None`: content_type_header = self.headers.get('Content-Type'); content_type, _ = parse_options_header(content_type_header)`
- at_risk `starlette/requests.py`: `Rejects when `'app' in self.scope`: raises HTTPException 400`
- at_risk `starlette/requests.py`: `Requires `parse_options_header is not None` (assert)`

**[`3bc0e619`](https://github.com/encode/starlette/commit/3bc0e6190d13f280bea822bce957c2903043aa30) Use byte length for typed `memoryview` streaming chunks (#3772)**
- at_risk `starlette/responses.py`: `When `scope['type'] == 'websocket'`: send = self._wrap_websocket_denial_send(send); return`

**[`8ec9638f`](https://github.com/encode/starlette/commit/8ec9638ffc211b4561366ce634a4770acf26695c) Strip only matching outer quotes from `Config` env file values (#3720)**
- violation `starlette/config.py`: `When `'=' in line and (not line.startswith('#'))`: key, value = line.split('=', 1); key = key.strip(); value = value.strip().strip('"\''); file_values[key] = va` → `When `'=' in line and (not line.startswith('#'))`: key, value = line.split('=', 1); key = key.strip(); value = value.strip(); file_values[key] = value`
- at_risk `starlette/websockets.py`: `Requires `scope['type'] == 'websocket'` (assert)`
- at_risk `starlette/datastructures.py`: `Requires `len(args) < 2` (assert)`
- at_risk `starlette/requests.py`: `Requires `scope['type'] == 'http'` (assert)`
- at_risk `starlette/testclient.py`: `When `headers is None`: headers = {}`

**[`41144325`](https://github.com/encode/starlette/commit/41144325474acf3c4c2e3187ea896815f962bef4) Default omitted `http.response.start` headers in middlewares (#3721)**
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.start'`: self.initial_message = message; headers = Headers(raw=self.initial_message['headers']); self.content_encoding_set `
- at_risk `starlette/middleware/base.py`: `Rejects when `app_exc is not None and (not exception_already_raised)`: raises app_exc`
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.body' and (not self.started)`: self.started = True; body = message.get('body', b''); more_body = message.get('more_body', F`
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.body'`: body = message.get('body', b''); more_body = message.get('more_body', False); message['body'] = await self.apply_co`
- at_risk `starlette/middleware/base.py`: `Requires `message['type'] == 'http.response.start'` (assert)`

**[`fb3e8181`](https://github.com/encode/starlette/commit/fb3e818178da3e0c52fda3d28f87995009cae7f0) Compare remaining `Match` members by identity in routing (#3722)**
- at_risk `starlette/routing.py`: `When `match is Match.PARTIAL and partial is None`: partial = route; partial_scope = child_scope`
- at_risk `starlette/routing.py`: `When `scope['type'] == 'lifespan'`: return`
- at_risk `starlette/routing.py`: `When `scope['type'] == 'http' and self.redirect_slashes and (route_path != '/')`: redirect_scope = dict(scope)`
- at_risk `starlette/routing.py`: `When `scope['type'] == 'http'`: response = PlainTextResponse('Not Found', status_code=404)`
- at_risk `starlette/routing.py`: `When `partial is not None`: scope['route'] = partial; return`

**[`a579222b`](https://github.com/encode/starlette/commit/a579222b161e5407cd311c32648ed7c845bda4a4) Include `HEAD` in the `Allow` header of `HTTPEndpoint` 405 responses (#3585)**
- at_risk `starlette/endpoints.py`: `Requires `scope['type'] == 'http'` (assert)`
- at_risk `benchmarks/urlencoded_benchmark.py`: `When `case.expected_error is None`: expected_status = 200; expected_body = f'{case.fields}:{sum((len(value) for _, value in fields))}'.encode()`
- at_risk `starlette/websockets.py`: `Requires `scope['type'] == 'websocket'` (assert)`
- at_risk `starlette/datastructures.py`: `Requires `len(args) < 2` (assert)`
- at_risk `benchmarks/multipart_benchmark.py`: `Requires `messages == [{'type': 'http.response.start', 'status': expected_status, 'headers': []}, {'type': 'http.response.body', 'body': expected_body}]` (asser`

**[`0a15da39`](https://github.com/encode/starlette/commit/0a15da395d13e8eb6ecadeb6f4928d7d7c493fc8) Include allowed methods in StaticFiles 405 responses (#3640)**
- at_risk `starlette/staticfiles.py`: `Rejects when `stat_result and stat.S_ISREG(stat_result.st_mode)`: returns HTTP 404`
- at_risk `starlette/staticfiles.py`: `When `stat_result is not None and stat.S_ISREG(stat_result.st_mode)`: return self.file_response(full_path, stat_result, scope)`
- at_risk `starlette/staticfiles.py`: `Rejects when `scope['method'] not in ('GET', 'HEAD')`: raises HTTPException 405`
- at_risk `starlette/staticfiles.py`: `Rejects when `exc.errno == errno.ENAMETOOLONG`: raises HTTPException 404`
- at_risk `starlette/staticfiles.py`: `Requires `scope['type'] == 'http'` (assert)`

**[`6beaa2e3`](https://github.com/encode/starlette/commit/6beaa2e39d3381e1d7ddb89d4cc7cbb8c7ac0961) Preserve response trailers through GZipMiddleware (#3565)**
- violation `starlette/middleware/gzip.py`: `DEFAULT_EXCLUDED_CONTENT_TYPES = ('application/gzip', 'application/x-gzip', 'application/zip', 'audio/*', 'font/woff', 'font/woff2', 'image/avif', 'imag…` → `DEFAULT_EXCLUDED_CONTENT_TYPES = ('application/grpc', 'application/gzip', 'application/x-gzip', 'application/zip', 'audio/*', 'font/woff', 'font/woff2',…`
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.start'`: self.initial_message = message; headers = Headers(raw=self.initial_message['headers']); self.content_encoding_set `
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.body' and (not self.started)`: self.started = True; body = message.get('body', b''); more_body = message.get('more_body', F`
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.body'`: body = message.get('body', b''); more_body = message.get('more_body', False); message['body'] = await self.apply_co`
- at_risk `starlette/websockets.py`: `Requires `scope['type'] == 'websocket'` (assert)`

**[`5b544ced`](https://github.com/encode/starlette/commit/5b544ced7345d8b2315419ecaded4b52bffe6b76) Send response start immediately when GZipMiddleware cannot compress (#3631)**
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.start'`: self.initial_message = message; headers = Headers(raw=self.initial_message['headers']); self.content_encoding_set `
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.body' and (not self.started)`: self.started = True; body = message.get('body', b''); more_body = message.get('more_body', F`
- at_risk `starlette/middleware/gzip.py`: `When `message_type == 'http.response.body'`: body = message.get('body', b''); more_body = message.get('more_body', False); message['body'] = await self.apply_co`

**[`7cb2f09c`](https://github.com/encode/starlette/commit/7cb2f09c1858ea1400afbd355a900ce14d720533) Mark sessions as accessed when popping existing keys (#3186)**
- at_risk `starlette/staticfiles.py`: `Rejects when `stat_result and stat.S_ISREG(stat_result.st_mode)`: returns HTTP 404`
- at_risk `starlette/middleware/wsgi.py`: `When `name == 'content-type'`: corrected_name = 'CONTENT_TYPE'`
- at_risk `starlette/routing.py`: `When `self.name is not None and name == self.name and ('path' in path_params)`: path = path_params.pop('path'); host, remaining_params = replace_params(self.hos`
- at_risk `starlette/datastructures.py`: `When `username is not None`: userpass = username; netloc = f'{userpass}@{netloc}'`
- at_risk `starlette/datastructures.py`: `Requires `not url` (assert)`

</details>
