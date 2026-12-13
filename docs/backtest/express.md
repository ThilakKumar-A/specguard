# SpecGuard backtest: expressjs/express

Replayed past PRs against the approved spec as of each PR's base · head `43fca52d28` · tests not run (spec engine only) · median 0.65s per PR

> Spec: this repo had no committed SpecGuard spec, so each base was scanned and **every extracted rule approved** (stricter than a human review, which would reject some rules as noise).

| PRs | Replayed | Would have blocked | Sent to review | Passed | Errors |
|---|---|---|---|---|---|
| Later reverted | 13 | **1/13 (8%)** | 0/13 (0%) | 12 | 0 |
| Never reverted (control) | 11 | **1/11 (9%)** | 3/11 (27%) | 7 | 0 |

Block rate on reverted PRs vs ordinary PRs: **1/13 (8%)** vs **1/11 (9%)**. The control rate is the cost: how often normal work would have needed a spec owner's approval.

## Later reverted

| PR | Verdict | Findings | Reverted by |
|---|---|---|---|
| [`2f64f68c`](https://github.com/expressjs/express/commit/2f64f68c37c64ae333e41ff38032d21860f22255) sec: security patch for CVE-2024-51999 | ✅ pass | — | [`697547cd`](https://github.com/expressjs/express/commit/697547cde621d8b0a47b4fff6e98b29337f8c980) Revert "sec: security patch for CVE-2024-51999" |
| [`31b2e2d7`](https://github.com/expressjs/express/commit/31b2e2d7b4774eed16a93f9a8a20a9967e91e524) fix behavior of multiple app.VERB for the same path | ✅ pass | — | [`7f049164`](https://github.com/expressjs/express/commit/7f049164b7f253166b43b789475971d6dd8ec2c0) Revert "fix behavior of multiple app.VERB for the  |
| [`138d74ae`](https://github.com/expressjs/express/commit/138d74aefa75b0287aab8a905406553ecd3073c5) remove charset from json responses. Closes #1631 | ✅ pass | — | [`6cf6c8b9`](https://github.com/expressjs/express/commit/6cf6c8b9187d9c61d29cfc439373f2cd9d53d289) Revert "remove charset from json responses. Closes |
| [`2bba69f6`](https://github.com/expressjs/express/commit/2bba69f6333eddaa140346ef3ee3226c5efb5195) remove old OPTIONS default response | ⛔ blocked | removed 1, at_risk 1 | [`c3bd65ed`](https://github.com/expressjs/express/commit/c3bd65eda2fd6abe9775d32da4944e802111de1a) Revert "remove old OPTIONS default response" |
| [`28b8a3b5`](https://github.com/expressjs/express/commit/28b8a3b5f72829fecdaea5f0d585654470337a9a) fix infinite loop when res.send(status) is undefined. Closes #1623 | ✅ pass | — | [`10b21b41`](https://github.com/expressjs/express/commit/10b21b41f72cb38567b3a06759fb056feb1ac8fc) Revert "fix infinite loop when res.send(status) is |
| [`6f6eec7d`](https://github.com/expressjs/express/commit/6f6eec7d8d929112a37de61c6b78a50bd9f46a73) add 'etag' option | ✅ pass | — | [`9bd86cdd`](https://github.com/expressjs/express/commit/9bd86cdddc5f78f37f0c33ba7f094977e7aaf0cb) Revert "add 'etag' option" |
| [`6aaa7dc2`](https://github.com/expressjs/express/commit/6aaa7dc26dc12de5f91e5f747408f121fb39d2cc) Added + support to the router | ✅ pass | — | [`140efb57`](https://github.com/expressjs/express/commit/140efb574c4d10e11f7a0fc83b6c51ec674165c3) Revert "Added + support to the router" |
| [`0ae18bca`](https://github.com/expressjs/express/commit/0ae18bca6075c8f6d9a7d58405c5f52c1ae61958) removed jsonp stripping | ✅ pass | — | [`60d16eab`](https://github.com/expressjs/express/commit/60d16eab777938eeddb0468eb444607ee22ad388) Revert "removed jsonp stripping" |
| [`45590415`](https://github.com/expressjs/express/commit/45590415a6668ec5fc3e792b482f06b297b1a388) only register error handlers once | ✅ pass | — | [`252f3306`](https://github.com/expressjs/express/commit/252f3306584fe015e57b8264f56b39773db2a922) Revert "only register error handlers once" |
| [`115765e1`](https://github.com/expressjs/express/commit/115765e1ee0f61b9a8bc01f5ec74f69a59524ae3) Clone / reverse plugins ONCE | ✅ pass | — | [`7afa5c7b`](https://github.com/expressjs/express/commit/7afa5c7b433d3c391975128e1931669fd6a6cf11) Revert "Clone / reverse plugins ONCE" |
| [`27b27af7`](https://github.com/expressjs/express/commit/27b27af7cd6ac325a5a1cdc6cc3406cb6892ff0d) Renamed session Base | ✅ pass | — | [`135afb08`](https://github.com/expressjs/express/commit/135afb0883dda9c4c95642b4b8a91280f7fe4428) Revert "Renamed session Base" - haha :) just kiddi |
| [`0950083d`](https://github.com/expressjs/express/commit/0950083da24377142418e0a8dd14e883ba7db210) Only unshift support libs once | ✅ pass | — | [`28df1507`](https://github.com/expressjs/express/commit/28df150784ab628b5354be523b23fffa5118aeb8) Revert "Only unshift support libs once" |
| [`f714945b`](https://github.com/expressjs/express/commit/f714945bbbb8f4b8b9be18f8d6c6c435f2718d85) Fixed relative require of Class | ✅ pass | — | [`18dd495d`](https://github.com/expressjs/express/commit/18dd495d99ba079981df458ebd4b9859082b497d) Revert "Fixed relative require of Class" |

<details><summary>Why (approved rule → what the PR changed it to)</summary>

**[`2bba69f6`](https://github.com/expressjs/express/commit/2bba69f6333eddaa140346ef3ee3226c5efb5195) remove old OPTIONS default response**
- removed `lib/router/index.js`: `When `!route && 'OPTIONS' == req.method`: return self._options(req, res);`
- at_risk `lib/router/index.js`: `When `fn.length < 4`: return callbacks(err);`

</details>

## Never reverted (control)

| PR | Verdict | Findings | Reverted by |
|---|---|---|---|
| [`9169cbe1`](https://github.com/expressjs/express/commit/9169cbe1127ed1f9bc4f80a70b82c412467dd156) docs: add missing apostrophe in example (#7483) | ✅ pass | — |  |
| [`59e205a5`](https://github.com/expressjs/express/commit/59e205a57a04fced6bb7b8ec0b5dec29461a9996) Upgrade `content-disposition` (#7233) | 🟠 review | at_risk 5 |  |
| [`9efc29e2`](https://github.com/expressjs/express/commit/9efc29e280018dafc1f0617f3a3d28f4e463b7be) docs: fix pass-through typos (#7509) | ✅ pass | — |  |
| [`91d333b4`](https://github.com/expressjs/express/commit/91d333b4cfea158c9798d32e6665d36bd8e37c3d) docs(res.location): clean up deprecated back string references (#7406) | ✅ pass | — |  |
| [`ae6dd376`](https://github.com/expressjs/express/commit/ae6dd37680e3a00618d6c8a3e522f0ee4eeba1a4) feat: allow conditional revalidation for QUERY requests (#7366) | ✅ pass | — |  |
| [`9d8223d9`](https://github.com/expressjs/express/commit/9d8223d92ee81137a50a28eb6ad55a096791091d) fix: replace deprecated trimRight() with trimEnd() (#7265) | ⛔ blocked | violation 1 |  |
| [`6c4249fe`](https://github.com/expressjs/express/commit/6c4249feec8ab40631817c8e7001baf2ed022224) docs: replace dummy with placeholder in example comments (#7064) | ✅ pass | — |  |
| [`8c2fcfcb`](https://github.com/expressjs/express/commit/8c2fcfcb7d37c9c2e89363b7b86a092768c3a8a3) docs: fix typos and a stale API reference in lib comments (#7512) | ✅ pass | — |  |
| [`90ec6206`](https://github.com/expressjs/express/commit/90ec6206d3275fdf2787f2028c6f48a2d92e8042) Improve error logging by logging full error object (#6464) | ✅ pass | — |  |
| [`9a34acf0`](https://github.com/expressjs/express/commit/9a34acf03cb818ff3f8bc40e44176e277a25cbb9) fix(res.send): preserve ETag generation with Transfer-Encoding (#7459) | 🟠 review | at_risk 18 |  |
| [`18e5985b`](https://github.com/expressjs/express/commit/18e5985b8a9d5e8423db0a9121f22bdaecd5b120) fix(res.send): add Content-Length header only if Transfer-Encoding is  | 🟠 review | at_risk 18 |  |

<details><summary>Why (approved rule → what the PR changed it to)</summary>

**[`59e205a5`](https://github.com/expressjs/express/commit/59e205a57a04fced6bb7b8ec0b5dec29461a9996) Upgrade `content-disposition` (#7233)**
- at_risk `lib/response.js`: `When `key.toLowerCase() !== 'content-disposition'`: headers[key] = opts.headers[key]`
- at_risk `lib/response.js`: `When `typeof filename === 'object' && (typeof options === 'function' || options === undefined)`: name = null opts = filename`
- at_risk `lib/response.js`: `When `typeof filename === 'function'`: done = filename; name = null; opts = null`
- at_risk `lib/response.js`: `When `typeof options === 'function'`: done = options opts = null`
- at_risk `examples/downloads/index.js`: `When `err.status !== 404`: return next(err);`

**[`9d8223d9`](https://github.com/expressjs/express/commit/9d8223d92ee81137a50a28eb6ad55a096791091d) fix: replace deprecated trimRight() with trimEnd() (#7265)**
- violation `lib/request.js`: `When `val.indexOf(',') !== -1`: val = val.substring(0, val.indexOf(',')).trimRight()` → `When `val.indexOf(',') !== -1`: val = val.substring(0, val.indexOf(',')).trimEnd()`

**[`9a34acf0`](https://github.com/expressjs/express/commit/9a34acf03cb818ff3f8bc40e44176e277a25cbb9) fix(res.send): preserve ETag generation with Transfer-Encoding (#7459)**
- at_risk `lib/response.js`: `When `this.statusCode === 205`: this.set('Content-Length', '0') this.removeHeader('Transfer-Encoding') chunk = ''`
- at_risk `lib/response.js`: `When `204 === this.statusCode || 304 === this.statusCode`: this.removeHeader('Content-Type'); this.removeHeader('Content-Length'); this.removeHeader('Transfer-E`
- at_risk `lib/response.js`: `When `!generateETag && chunk.length < 1000`: len = Buffer.byteLength(chunk, encoding)`
- at_risk `lib/response.js`: `When `typeof options === 'function'`: done = options; opts = {};`
- at_risk `lib/response.js`: `When `key.toLowerCase() !== 'content-disposition'`: headers[key] = opts.headers[key]`

**[`18e5985b`](https://github.com/expressjs/express/commit/18e5985b8a9d5e8423db0a9121f22bdaecd5b120) fix(res.send): add Content-Length header only if Transfer-Encoding is not present (#4893)**
- at_risk `lib/response.js`: `When `this.statusCode === 205`: this.set('Content-Length', '0') this.removeHeader('Transfer-Encoding') chunk = ''`
- at_risk `lib/response.js`: `When `204 === this.statusCode || 304 === this.statusCode`: this.removeHeader('Content-Type'); this.removeHeader('Content-Length'); this.removeHeader('Transfer-E`
- at_risk `lib/response.js`: `When `!generateETag && chunk.length < 1000`: len = Buffer.byteLength(chunk, encoding)`
- at_risk `lib/response.js`: `When `typeof options === 'function'`: done = options; opts = {};`
- at_risk `lib/response.js`: `When `key.toLowerCase() !== 'content-disposition'`: headers[key] = opts.headers[key]`

</details>
