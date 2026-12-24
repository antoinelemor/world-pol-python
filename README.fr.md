# [![WorldPol pour Python](docs/worldpol-python.svg)](https://world-pol.com/?lang=fr)

[English](README.md) · [Guide de l’API](https://world-pol.com/api/v1?lang=fr) · [Demander une clé](https://world-pol.com/acces?lang=fr#api) · [Client R](https://github.com/antoinelemor/world-pol-R/blob/main/README.fr.md)

WorldPol recueille et conserve chaque jour les publications des responsables politiques et des organisations internationales sur X, Bluesky, Facebook, Instagram, VK et Telegram, ainsi que des articles de sites officiels et de sites personnels. Le client Python permet de retrouver les publications d’une même personne sur plusieurs réseaux et de les rattacher à son mandat et, le cas échéant, à sa circonscription.

## Installer le client

Le client utilise uniquement la bibliothèque standard de Python (version 3.10 ou ultérieure). Exécutez ces commandes dans l’environnement virtuel de votre projet.

```sh
git clone https://github.com/antoinelemor/world-pol-python.git
cd world-pol-python
python -m pip install .
```

**Accès à l’API.** Choisissez un palier lors de votre [demande d’accès](https://world-pol.com/acces?lang=fr#api). Si vous avez déjà un compte, [demandez une clé pour ce compte](https://world-pol.com/confidentialite?lang=fr&reason=api#contact). Votre clé d’accès sert à vous connecter au site. Le client utilise une clé d’API distincte.

Avant de lancer Python, utilisez votre gestionnaire de secrets pour définir la variable d’environnement `WORLDPOL_API_KEY`. Pour saisir la clé sans l’afficher dans une session interactive, exécutez `from getpass import getpass`, puis remplacez `WorldPol()` par `WorldPol(key=getpass())`. Gardez votre clé hors des scripts, des carnets et des fichiers partagés.

## Lire les dernières publications

Cette requête renvoie les cinq dernières publications des membres de l’Assemblée nationale du Québec recensées par WorldPol, tous réseaux confondus.

```python
from worldpol_client import WorldPol

api = WorldPol()
publications = api.posts(institution="QC", limit=5)

for publication in publications:
    print(publication["posted_at"], publication["platform"], publication["kind"])
    print(publication["text"], publication["url"])
```

Chaque page contient une liste de dictionnaires, ici dans `publications.data`. Vérifiez le champ `truncated` avant d’analyser le texte. Le champ `url` donne le lien vers la publication d’origine lorsqu’il est disponible.

## Retrouver une institution ou une personne

Le filtre `country="CA"` permet de consulter la liste des institutions canadiennes. Le filtre `institution="CA"` désigne la Chambre des communes et `institution="QC"`, l’Assemblée nationale du Québec.

```python
for institution in api.institutions(country="CA"):
    print(institution["id"], institution["name_fr"])

membres = api.people(institution="QC", limit=10)
if membres.data:
    membre = membres.data[0]
    print(membre["name"], membre["district"], membre["platforms"])
    for publication in api.posts(person_id=membre["id"], platform="bluesky"):
        print(publication["posted_at"], publication["text"])
```

L’identifiant `id` d’une personne dans le répertoire correspond au champ `person_id` de ses publications. Ces deux champs permettent de croiser les données même si la personne utilise des noms de compte différents selon les réseaux.

## Compter les publications par réseau

Combien de fois les membres de l’Assemblée ont-ils publié sur chaque réseau au cours des sept dernières journées complètes ? Les dates correspondent aux jours de publication en temps universel (UTC). Le premier et le dernier jour sont inclus.

```python
from collections import Counter
from datetime import datetime, timedelta, timezone

acces = api.me()
jour = datetime.now(timezone.utc).date()
filtres = dict(
    institution="QC",
    since=jour - timedelta(days=7),
    until=jour - timedelta(days=1),
    limit=acces["page_size"],
)

totaux = Counter()
for page in api.pages("posts", max_pages=5, **filtres):
    totaux.update(publication["platform"] for publication in page)
    curseur = page.next_cursor

print(totaux)
if curseur is not None:
    print("Décompte partiel. Il reste des pages à consulter.")
```

**Quand le décompte est-il complet ?** L’exemple lit au plus cinq pages. Si `curseur` contient une valeur, conservez vos totaux et poursuivez avec `api.pages("posts", cursor=curseur, max_pages=5, **filtres)` en utilisant le même compte. La dernière page renvoie `None` dans `page.next_cursor`.

Le décompte inclut les réponses, les citations et les republications. Pour compter uniquement les publications originales, retenez les lignes où `publication["kind"] == "post"`. La couverture varie selon les pays et les réseaux. Consultez la [méthode](https://world-pol.com/methode?lang=fr) et les [conditions d’accès](https://world-pol.com/conditions?lang=fr#api).

## Lire les résultats

| Champ | Signification |
| --- | --- |
| `posted_at` | Date et heure de publication |
| `collected_at` | Premier relevé de la publication par WorldPol |
| `updated_at` | Dernier relevé des interactions, le cas échéant |
| `likes`, `replies`, `reposts`, `quotes`, `views` | Un zéro observé vaut `0`. Une mesure absente vaut `None`. |

Les méthodes `institutions()`, `people()` et `posts()` acceptent `country`, `institution`, `limit` et `cursor`. Les filtres se cumulent. Pour les publications, vous pouvez aussi préciser `person_id`, `platform` (`x`, `bluesky`, `facebook`, `instagram`, `vk`, `telegram`, `official`, `website`), `since` et `until` (objet `date` ou date au format `AAAA-MM-JJ`). Avec `official`, les publications sont des articles que des sites officiels consacrent à un dirigeant ; avec `website`, des articles tirés du site personnel d’un élu. Le [schéma OpenAPI](https://world-pol.com/api/v1/openapi.json?lang=fr) décrit tous les champs.

## Consulter ses quotas

La méthode `api.me()` indique votre palier, la date d’expiration de la clé et vos quotas. Chaque page compte pour une requête. Le compteur `used_today` inclut la consultation du quota et revient à zéro à minuit UTC. Par défaut, chaque page contient au plus 20 résultats. Le champ `page_size` indique la taille maximale autorisée pour votre palier.

```python
acces = api.me()
print(acces["tier"], acces["expires_at"])
print(acces["daily"] - acces["used_today"], "requêtes restantes aujourd’hui")
print(acces["per_minute"], "requêtes par minute")
```

<details>
<summary>Comprendre une erreur et reprendre une requête</summary>

```python
from worldpol_client import RateLimitError, WorldPolError

try:
    page = api.posts(institution="QC", limit=5)
except RateLimitError as erreur:
    print("Quota atteint. Délai en secondes", erreur.retry_after)
except WorldPolError as erreur:
    print(erreur.status, erreur.code, erreur.retry_after)
```

- **400** · Vérifiez les filtres, les dates, le curseur et la taille de la page.
- **401** · Vérifiez que votre clé d’API est active et toujours valide.
- **429** · Vous avez atteint un quota. Patientez avant de reprendre la requête.
- **503** · Le service est temporairement indisponible. Réessayez plus tard.

Pour les codes 429 et 503, respectez le délai `retry_after` en secondes lorsqu’il est indiqué. Un délai ou un statut absent vaut `None`. Le client ne répète aucune requête automatiquement et ne suit aucune redirection. Le délai d’attente réseau est de 30 secondes par défaut. Pour le modifier, utilisez `WorldPol(timeout=60)`.

</details>

Après l’installation, lancez les tests hors ligne dans le répertoire du projet avec `python -m unittest discover -s tests`.
