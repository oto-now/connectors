# Une valeur dans le chemin d'une requête

Un argument placé dans un chemin (`/lists/{list_id}/items/{item_id}`) est un identifiant : il est validé, puis encodé, avant
tout envoi.

## Une seule fonction

`path_segment` (`oto/tools/common/path_segment.py`) et sa jumelle `pathSegment` (`ts/src/path-segment.ts`, exposée sous
`@otomata_tech/connectors/path-segment`) écrivent toute valeur d'un chemin. Elles jouent les mêmes cas,
`connectors/_cases/path_segment.yaml`.

Refusés avant l'envoi : le vide, `.`, `..`, `/`, `\`, `%`, un caractère de contrôle, et toute valeur qui n'est ni un
texte ni un entier. La moitié d'une paire de substitution UTF-16, qui ne s'écrit pas, est refusée aussi. Le reste est encodé,
comme par `encodeURIComponent`. Le refus nomme l'argument, jamais sa valeur, qui peut être une donnée personnelle, et dit quoi donner à la place.

`pattern` ajoute la forme exacte de l'identifiant, quand elle est connue. Dans une description, cette forme se dit au schéma
de l'argument (`pattern`, `format`), que l'hôte contrôle avant l'appel.

## Une barre oblique légitime

Elle se déclare, elle ne se devine pas : `call.path_slashes` associe un argument du chemin à ce que deviennent ses barres
obliques (règle 33 de la [fabrique](fabrique.md)). Une valeur ainsi déclarée peut porter un `%` : elle est alors validée telle que
donnée, décodée une fois, puis deux ; son `%` part encodé. Sous `encoded` et `refused`, `\` est admise et encodée elle aussi.

Un serveur peut décoder `%2F` avant de choisir la route : la valeur atteint alors un autre objet. `encoded` demande donc une
preuve écrite du service pour une création, une modification ou une suppression ; pour une lecture, une valeur réelle qui porte une
barre. Nos propres serveurs ne la reçoivent jamais. Sans preuve : `refused` si `%` sert, sinon aucune déclaration.

| Forme | La valeur est | Ce qui part | Exemple |
|---|---|---|---|
| `kept` | un chemin | chaque segment contrôlé et encodé, les barres gardées ; un segment vide est refusé | `guides/install` dans une base de connaissances |
| `encoded` | un seul segment qui porte des barres, chez un service qui le documente : une adresse, un nom saisi par une personne | tout est encodé | `https://www.example.com/` dans Search Console |
| `refused` | un seul segment qui peut porter `%` ou `\`, jamais `/`, même encodée | tout est encodé | `Marge 50%`, un nom de tableau |

```yaml
call:
  method: GET
  path: "/webmasters/v3/sites/{site_url}/sitemaps/{feedpath}"
  path_slashes: { site_url: encoded, feedpath: encoded }
```
