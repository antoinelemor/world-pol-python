# [![WorldPol for Python](docs/worldpol-python.svg)](https://world-pol.com/?lang=en)

[Français](README.fr.md) · [API guide](https://world-pol.com/api/v1?lang=en) · [Request a key](https://world-pol.com/acces?lang=en#api) · [R client](https://github.com/antoinelemor/world-pol-R)

Each day, WorldPol collects and archives posts by political leaders, legislators and international organisations on X, Bluesky, Facebook, Instagram, VK and Telegram, as well as articles from official sites and personal websites. The Python client lets you follow the same person across platforms and identify the office they hold and the constituency they represent.

## Install the client

Use Python 3.10 or later. The client needs only the standard library. In your project’s virtual environment, run these commands.

```sh
git clone https://github.com/antoinelemor/world-pol-python.git
cd world-pol-python
python -m pip install .
```

**API access.** Choose an API tier when you [apply for access](https://world-pol.com/acces?lang=en#api). If you already use WorldPol, [request a key for your account](https://world-pol.com/confidentialite?lang=en&reason=api#contact). Your website passkey is for signing in. The client uses a separate API key.

Use a secrets manager to set `WORLDPOL_API_KEY` before starting Python. In an interactive session, you can also use `from getpass import getpass` and replace `WorldPol()` below with `WorldPol(key=getpass())`. Keep the key out of scripts, notebooks and shared files.

## Read the latest posts

This query retrieves the five most recent posts in the database by members of the National Assembly of Québec, across all platforms.

```python
from worldpol_client import WorldPol

api = WorldPol()
recent = api.posts(institution="QC", limit=5)

for post in recent:
    print(post["posted_at"], post["platform"], post["kind"])
    print(post["text"], post["url"])
```

Each page holds a list of dictionaries in `recent.data`. Check `truncated` before analysing the text. The source link in `url` is available when WorldPol can identify the original post.

## Find an institution or a member

Use `country="CA"` to list institutions in Canada. Use `institution="CA"` for the House of Commons and `institution="QC"` for the National Assembly of Québec.

```python
for institution in api.institutions(country="CA"):
    print(institution["id"], institution["name_en"])

members = api.people(institution="QC", limit=10)
if members.data:
    member = members.data[0]
    print(member["name"], member["district"], member["platforms"])
    for post in api.posts(person_id=member["id"], platform="bluesky"):
        print(post["posted_at"], post["text"])
```

A directory entry’s `id` is the `person_id` on its posts. Use these two fields to join the data, even when the account names differ across platforms.

## Count posts by platform

How often did members of the Assembly post on each platform over the past seven complete days? The dates refer to publication time in UTC. Both dates are inclusive.

```python
from collections import Counter
from datetime import datetime, timedelta, timezone

access = api.me()
today = datetime.now(timezone.utc).date()
filters = dict(
    institution="QC",
    since=today - timedelta(days=7),
    until=today - timedelta(days=1),
    limit=access["page_size"],
)

counts = Counter()
for page in api.pages("posts", max_pages=5, **filters):
    counts.update(post["platform"] for post in page)
    cursor = page.next_cursor

print(counts)
if cursor is not None:
    print("Partial count. More pages are available.")
```

**When is the count complete?** The example stops after five pages or when it reaches the end. If `cursor` has a value, keep your counts and resume with `api.pages("posts", cursor=cursor, max_pages=5, **filters)` using the same account. Stop when `page.next_cursor` is `None`.

The count includes replies, quotes and reposts. To count only original posts, select rows where `post["kind"] == "post"`. Coverage varies across countries and platforms. See the [collection method](https://world-pol.com/methode?lang=en) and [access terms](https://world-pol.com/conditions?lang=en#api).

## Read the results

| Field | Meaning |
| --- | --- |
| `posted_at` | When the author published the post |
| `collected_at` | When WorldPol first collected it |
| `updated_at` | When WorldPol last measured engagement, if available |
| `likes`, `replies`, `reposts`, `quotes`, `views` | A measured zero is `0`. A missing measurement is `None`. |

`institutions()`, `people()` and `posts()` accept `country`, `institution`, `limit` and `cursor`. All filters apply together. For posts, you can also specify `person_id`, `platform` (`x`, `bluesky`, `facebook`, `instagram`, `vk`, `telegram`, `official`, `website`), `since` and `until` (a `date` or `YYYY-MM-DD`). With `official`, posts are articles that official sites publish about a leader; with `website`, they are articles from an elected official’s personal website. See the [OpenAPI schema](https://world-pol.com/api/v1/openapi.json?lang=en) for all fields.

## Check your limits

`api.me()` reports your tier, expiry date and request limits. Each page uses one request. Checking your access also counts towards `used_today`. The daily count resets at midnight UTC. Pages default to 20 records and can hold up to `page_size` records.

```python
access = api.me()
print(access["tier"], access["expires_at"])
print(access["daily"] - access["used_today"], "requests left today")
print(access["per_minute"], "requests per minute")
```

<details>
<summary>Handle errors and resume a query</summary>

```python
from worldpol_client import RateLimitError, WorldPolError

try:
    page = api.posts(institution="QC", limit=5)
except RateLimitError as error:
    print("Quota reached. Retry delay in seconds", error.retry_after)
except WorldPolError as error:
    print(error.status, error.code, error.retry_after)
```

- **400** · Check the filters, dates, cursor and page size.
- **401** · Check that your API key is active and has not expired.
- **429** · You have reached a request limit. Wait before resuming.
- **503** · The service is temporarily unavailable. Try again later.

For 429 and 503, respect `retry_after` in seconds when supplied. A missing delay or status is `None`. The client does not retry automatically or follow redirects. The default socket timeout is 30 seconds. To change it, use `WorldPol(timeout=60)`.

</details>

Run the offline tests in the repository with `python -m unittest discover -s tests`.
