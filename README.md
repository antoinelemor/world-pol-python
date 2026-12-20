# WorldPol for Python

[Français](README.fr.md) · [API reference](https://world-pol.com/api/v1?lang=en) · [Access](https://world-pol.com/acces?lang=en)

WorldPol links posts on X, Bluesky, Facebook and Instagram to public officials and international organisations. The Python client queries the directory and the posts using the same country and institution codes.

## Installation

Python 3.10 or later is required. The client uses only the standard library. With repository access, install it in your project environment.

```sh
git clone git@github.com:antoinelemor/world-pol-python.git
cd world-pol-python
python -m pip install .
```

Your WorldPol API key is separate from the passkey used on the website. Set `WORLDPOL_API_KEY` in your environment using a secrets manager. In an interactive session, you can also pass `key=getpass.getpass()` after importing `getpass`. Keep the key out of scripts, notebooks and shared output.

```python
from worldpol_client import WorldPol

api = WorldPol()
access = api.me()
print(access["tier"], access["used_today"], access["daily"], access["page_size"])
```

## What do members of the Canadian House of Commons post?

Look up the institution first. `country="CA"` selects Canada, while `institution="CA"` selects the Canadian House of Commons. A person’s `id` in the directory is the `person_id` on their posts.

```python
for institution in api.institutions(country="CA"):
    print(institution["id"], institution["name_en"])

people = api.people(institution="CA", limit=10)
if people.data:
    person = people.data[0]
    print(person["name"], person["platforms"])
    for post in api.posts(person_id=person["id"]):
        print(post["posted_at"], post["platform"], post["url"])
```

Count posts by platform for the previous seven complete UTC days. This example reads at most five pages and reports whether there is more to collect.

```python
from collections import Counter
from datetime import datetime, timedelta, timezone

today = datetime.now(timezone.utc).date()
filters = dict(institution="CA", since=today - timedelta(days=7),
               until=today - timedelta(days=1), limit=access["page_size"])
counts = Counter()
for page in api.pages("posts", max_pages=5, **filters):
    counts.update(post["platform"] for post in page)
    resume = page.next_cursor

print(counts)
if resume is not None:
    print("Partial count. More pages are available.")
    # Resume later with api.pages("posts", cursor=resume, **filters).
```

## Query options

| Method | Result |
| --- | --- |
| `me()` | Current tier, request limits, usage and expiry |
| `institutions()` | Codes, bilingual names and directory counts |
| `people()` | People and organisations, offices and platforms |
| `posts()` | Posts, source links, timestamps and available metrics |

All three lists accept `country`, `institution`, `limit` and `cursor`. Filters apply together. `posts()` also accepts `person_id`, `platform` (`x`, `bluesky`, `facebook`, `instagram`), `since` and `until` (inclusive UTC dates as `date` or `YYYY-MM-DD`). A page holds 20 records by default. `page.data` is a list of dictionaries. To resume, save `page.next_cursor` with the filters and use the same account. A value of `None` marks the last page.

A missing metric is `None`. A measured zero is `0`. Check `truncated` before analysing the text. Collection coverage varies by country and platform. Consult the [method](https://world-pol.com/methode?lang=en) and [access terms](https://world-pol.com/conditions?lang=en) when reporting results.

## Errors and quotas

Each page uses a request. The client does not follow redirects or retry automatically. The socket timeout defaults to 30 seconds. Change it with `WorldPol(timeout=60)`.

```python
from worldpol_client import RateLimitError, WorldPolError

try:
    page = api.posts(country="CA", platform="bluesky")
except RateLimitError as error:
    print("Quota reached. Retry delay in seconds", error.retry_after)
except WorldPolError as error:
    print(error.status, error.code)
```

HTTP 400 indicates invalid filters, page size or cursor. For 401, verify the key and its expiry. For 429 or 503, check `retry_after` and resume from the last saved cursor when permitted. A missing delay or HTTP status is `None`.

Run the offline tests after installation with `python -m unittest discover -s tests`.
