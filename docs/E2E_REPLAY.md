# Real-history replay: nsidnev/fastapi-realworld-example-app

39 real commits replayed as PRs against a fully-approved spec at their parent. Tests were not run (the app's suite needs Postgres), so this measures the spec engine alone.

| Verdict | Commits |
|---|---|
| pass | 23 |
| review | 8 |
| fail | 8 |
| crash | 0 |

- Crashes: **0**
- Spec size at parent: median 98 rules
- Spec build (scan + approve): median 0.05s
- `specguard check`: median 0.12s, max 0.24s
- Findings across all commits: removed 87, at_risk 76, moved 33, violation 26

## Every commit

| Commit | Subject | Files | Verdict | Findings | New rules | Blind spots |
|---|---|---|---|---|---|---|
| `be331c30` | Update fdf8821871d7_main_tables.py (#221) | 1 | pass | — | 0 | 0 |
| `728c6523` | update dependencies and add notice about project state (#242) | 12 | pass | — | 0 | 1 |
| `fa56dbac` | Use Pydantic's BaseSettings for project configuration (#219) | 22 | fail | at_risk 5, removed 4, violation 1 | 0 | 10 |
| `c1f40427` | Bump alembic from 1.7.1 to 1.7.4 (#211) | 3 | pass | — | 0 | 0 |
| `426bcb6c` | drop docker DB from tests and increase tests execution speed (#203) | 11 | pass | — | 0 | 0 |
| `c981a58e` | Bump mypy from 0.790 to 0.902 (#172) | 4 | pass | — | 0 | 0 |
| `eeb56396` | Bump pyjwt from 1.7.1 to 2.1.0 (#170) | 3 | review | at_risk 5 | 0 | 0 |
| `9f1be60d` | restore psycopg2-binary dependency and update requests (#128) | 5 | pass | — | 0 | 0 |
| `f3830df3` | update isort and move options to pyproject.toml (#96) | 7 | pass | — | 0 | 0 |
| `32916db3` | Bump black from 19.10b0 to 20.8b1 (#80) | 25 | pass | — | 0 | 0 |
| `e96b98ab` | acquire connection from db pool once per request (#62) | 1 | review | at_risk 10 | 0 | 2 |
| `1851f405` | remove ignore of formatting errors and fix them (#38) | 21 | pass | — | 0 | 0 |
| `56e7835e` | setup InterceptHandler more properly to handle uvicorn logs (#36) | 2 | review | — | 1 | 2 |
| `155ac540` | change SQL queries processing with using aiosql and pypika (#35) | 21 | fail | removed 32, at_risk 10 | 2 | 9 |
| `6403d8db` | Update deps (#25) | 24 | review | at_risk 2, moved 1 | 1 | 4 |
| `a5a4e73f` | Update deps (#10) | 6 | pass | — | 0 | 0 |
| `7f69c2a0` | Update dependencies (#9) | 35 | fail | at_risk 10, moved 3, violation 2 | 1 | 9 |
| `2d25cdd6` | support authorization through swagger (#8) | 10 | review | at_risk 11, moved 11 | 1 | 17 |
| `61bb195d` | RealWorld Refactoring (#7) | 139 | fail | removed 40, violation 17, moved 11 | 93 | 115 |
| `de9afb1a` | fixed missing status code in http_error_handler | 1 | pass | — | 0 | 1 |
| `0eceb181` | update deps | 7 | pass | — | 0 | 0 |
| `d0490d51` | exclude alembic from black and isort targets | 6 | pass | — | 0 | 0 |
| `a70f4b83` | reformat with black and isort | 20 | pass | — | 0 | 0 |
| `8038488c` | code refactoring for following pep8 | 14 | fail | at_risk 7, removed 6, moved 3 | 2 | 0 |
| `1b1fcd07` | fixed response for all comments for atricle | 3 | pass | — | 0 | 0 |
| `21626ffa` | update fastapi and remove hack for datetime | 8 | fail | violation 4, at_risk 4, removed 3 | 0 | 0 |
| `cb170ea5` | config from starlette replaced with dotenv for simplicity | 4 | pass | — | 0 | 0 |
| `8bd4529e` | add min and max connections vars in config | 2 | pass | — | 0 | 1 |
| `ce08506e` | added travis | 3 | pass | — | 0 | 2 |
| `5e6ef4e1` | possibly fixed heroku db connections error | 4 | pass | — | 0 | 2 |
| `a057074b` | possible fix for heroku | 2 | pass | — | 0 | 2 |
| `c67d5c5e` | heroku initial setup | 5 | pass | — | 0 | 0 |
| `71a283d3` | added docker; added license; changed readme | 9 | pass | — | 0 | 0 |
| `3bcccc7a` | import fix | 1 | pass | — | 0 | 0 |
| `647098cc` | comments implemented; checked full app with postman tests from realwor | 18 | fail | at_risk 7, violation 2 | 13 | 7 |
| `16efe620` | implemented articles; fixed some model errors; fixed readme; added log | 20 | fail | at_risk 5, removed 2, moved 2 | 41 | 28 |
| `84144685` | changed user retrieving dependency; implemented profiles part | 7 | review | moved 2 | 13 | 12 |
| `4ec6d54f` | users implemented; readme fixed; db connection fixed | 12 | review | — | 30 | 19 |
| `ef06287d` | base for sql version | 29 | review | — | 3 | 14 |

## Why commits were blocked

**`fa56dbac` Use Pydantic's BaseSettings for project configuration (#219)**
- violation: `Rejects when `token_prefix != JWT_TOKEN_PREFIX`: raises HTTPException` → `Rejects when `token_prefix != settings.jwt_token_prefix`: raises HTTPException`
- removed: `LOGGERS = ('uvicorn.asgi', 'uvicorn.access')`
- removed: `VERSION = '0.0.0'`

**`155ac540` change SQL queries processing with using aiosql and pypika (#35)**
- removed: `_ORDER_QUERY = '\nORDER BY a.created_at\n'`
- removed: `GET_USER_BY_USERNAME_QUERY = '\nSELECT id,\n username,\n email,\n salt,\n hashed_password,\n bio,\n image,\n created_at,\n updated_at\nFROM users\nW…`
- removed: `CREATE_TAGS_THAT_DONT_EXIST = '\nINSERT INTO tags (tag)\nVALUES ($1)\nON CONFLICT DO NOTHING\n'`

**`7f69c2a0` Update dependencies (#9)**
- violation: `IS_ARTICLE_FAVORITED_BY_USER_QUERY = '\nSELECT CASE WHEN user_id IS NULL THEN FALSE ELSE TRUE END AS favorited\nFROM favorites\nWHERE\n user_id = (SELECT id…` → `IS_ARTICLE_FAVORITED_BY_USER_QUERY = '\nSELECT CASE WHEN count(user_id) > 0 THEN TRUE ELSE FALSE END AS favorited\nFROM favorites\nWHERE\n user_id = (SELECT…`
- violation: `UserInUpdate.image: Optional[UrlStr] = None` → `UserInUpdate.image: Optional[HttpUrl] = None`

**`61bb195d` RealWorld Refactoring (#7)**
- removed: `Exposes DELETE /articles/{slug}`
- removed: `Rejects when `not dbuser`: raises HTTPException 'User not found'`
- violation: `Profile.image: Optional[UrlStr] = None` → `Profile.image: Optional[str] = None`

**`8038488c` code refactoring for following pep8**
- removed: `Comment.updatedAt: datetime`
- removed: `Article.createdAt: datetime`
- removed: `DateTimeModel.updatedAt: Optional[datetime] = Schema(..., alias='updated_at')`

**`21626ffa` update fastapi and remove hack for datetime**
- violation: `Comment.updatedAt: str` → `Comment.updatedAt: datetime`
- removed: `Comment.body: str`
- violation: `Article.createdAt: str` → `Article.createdAt: datetime`

**`647098cc` comments implemented; checked full app with postman tests from realwor**
- violation: `DateTimeModel.updatedAt: datetime = Schema(..., alias='updated_at')` → `DateTimeModel.updatedAt: Optional[datetime] = Schema(..., alias='updated_at')`
- violation: `DateTimeModel.createdAt: datetime = Schema(..., alias='created_at')` → `DateTimeModel.createdAt: Optional[datetime] = Schema(..., alias='created_at')`

**`16efe620` implemented articles; fixed some model errors; fixed readme; added log**
- removed: `DBModelMixin.updatedAt: Optional[datetime] = Schema(None, alias='updated_at')`
- removed: `DBModelMixin.createdAt: Optional[datetime] = Schema(None, alias='created_at')`

