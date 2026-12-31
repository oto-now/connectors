# La sortie d'une fonction

- **Statut** : validé par le mainteneur le 29/09/2026 (issu du [format de description](format-de-description.md))
- **Dernière révision** : 2026-12-31

## Résumé

`output` dit ce que l'agent reçoit de la réponse d'un appel : la liste à déballer (`items`), les clés qu'elle perd avant de l'atteindre (`strip`, chacune par un chemin à points), les seules clés qu'un objet embarqué garde (`keep`, proposé), les clés de premier niveau gardées (`projection`), un schéma de sortie (`schema`), et, pour juger les chemins de `strip` et de `keep`, un exemple de réponse inventé (`sample`). Un fichier rendu est une autre forme d'`output`, exclusive de celles-ci ([fichiers](fichiers.md)).

## Contexte

- Une réponse de tiers porte souvent ce que l'agent ne doit pas voir : une adresse signée (un enregistrement, une photo, un lien de signature), un secret (le secret de signature d'un webhook), un pixel de suivi.
- Une réponse emballe ses données (`{"call": {…}}`, `{"data": […]}`) : la clé à retirer est sous un objet ou dans chaque élément d'une liste.

## Objectifs et non-objectifs

- Aucun secret ni adresse ouverte sans connexion ne sort vers l'agent.
- Désigner une clé emboîtée sans langage de requête, et vérifier qu'un chemin désigne quelque chose.
- Hors objectif : un contrat de la réponse du tiers. L'exemple est une garde de la fabrique, pas une documentation de l'API.

## Conception

`items` est le chemin de la liste à déballer ; un objet unique n'est pas déballé, la description dit où lire. `projection` garde des clés de premier niveau. `schema` est un schéma de sortie fermé, à propriétés déclarées.

**Retirer de la sortie.** `output.strip` `output.strip` liste des clés que la réponse perd avant d'atteindre l'agent, chacune par son chemin, des clés séparées par des points. Une entrée sans point est une clé de premier niveau ; `call.recording` désigne la clé `recording` de l'objet `call` d'une réponse emballée.

```yaml
# Une téléphonie qui emballe sa réponse : { "call": { "id": 1, "recording": "<adresse signée>", … } }.
- name: get_call
  output:
    strip: [call.recording, call.voicemail]
    sample: { call: { id: 1, recording: "https://files.example.test/r.mp3", voicemail: "https://files.example.test/v.mp3" } }
# La liste des appels : chaque élément de `calls` est un appel, sans emballage.
- name: list_calls
  output: { items: calls, strip: [recording, voicemail] }
```

- Le chemin part de chaque élément de la liste quand `items` est déclaré, de la réponse entière sinon.
- Une liste rencontrée en chemin se traverse : le reste du chemin vaut pour chacun de ses éléments (`participants.recording`), listes de listes comprises ; une réponse qui est elle-même une liste, sans `items`, se traverse de même. Un segment n'est jamais un indice : `0` est une clé.
- Une valeur absente, nulle ou scalaire là où le chemin attend un objet n'a rien à retirer, sans erreur : un champ facultatif peut manquer (un appel sans messagerie n'a pas de `voicemail`). Une clé présente est retirée quelle que soit sa valeur, `null` comprise.
- `strip` s'applique avant `projection`, qui reste au premier niveau.
- Limite assumée : une clé qui contient elle-même un point ne se désigne pas.
- La fabrique refuse (règle 18, [fabrique](fabrique.md)) un chemin mal formé (segment vide, point en tête, en fin ou doublé : `strip_path_malformed`), déclaré deux fois (`strip_path_twice`), ou sous un autre chemin de la liste, qui le retire déjà en entier (`strip_path_overlaps`) ; le schéma refuse aussi une liste vide.
- **L'exemple de réponse** (`output.sample`) : une réponse brute de l'API, inventée, exigée dès qu'un chemin de `strip` porte un point. La fabrique y juge chaque chemin de `strip` (règle 19) : un chemin désigne quelque chose s'il atteint sa clé dans au moins un élément de l'exemple, relatif à `items` et à travers les listes comme à l'exécution ; sinon elle refuse (`strip_path_absent` : une faute de frappe sur la dernière clé, un parent absent). Elle refuse aussi un chemin à points sans exemple (`strip_path_unsampled`) et un exemple sans chemin à points (`strip_sample_unused`) : il n'a pas d'autre usage, et un exemple sans usage vieillit en silence. Une clé de premier niveau seule ne l'exige pas.
- L'exemple est **une garde, pas un contrat de réponse** : ni validation à l'exécution, ni documentation de l'API, ni source de types. Il ne sort ni dans la sortie TypeScript ni dans les données Python : l'hôte ne le voit jamais.
- Il ne contient que des **valeurs inventées**, jamais recopiées d'une réponse réelle ni d'une documentation publique : adresses en `example.test`, identifiants manifestement factices (`c-0`). La fabrique refuse (`strip_sample_foreign_address`) toute adresse (`scheme://hôte`, courriel) hors des domaines réservés aux tests (`.test`, `.example`, `.invalid`, `localhost`, `example.com`, `.net`, `.org`), et des identifiants dans une adresse (un nom et un mot de passe avant l'hôte) ; son message dit où, jamais la valeur. Un jeton ne se reconnaît pas à sa forme générale : la relecture reste la garde.
- Les cas communs (`connectors/_cases/strip.yaml`, [fabrique](fabrique.md)) disent, sur des réponses simulées, ce que l'agent reçoit.

**Garder des clés d'un objet embarqué (`output.keep`).** *Proposé le 2026-12-04 (issue #350), à valider par le mainteneur.* `strip` est une liste noire : un champ que l'éditeur ajoute à un objet sort vers l'agent sans que la description le sache. Pour un objet embarqué qui porte une donnée personnelle (le patient d'une facture), `output.keep` est une liste blanche à chemin : l'objet ne garde que les clés listées, le reste de la réponse sort intact.

```yaml
# Une facture qui embarque son patient : { "id": "i-1", "total": 120, "patient": { "id": …, "first_name": …, "birth_date": …, … } }.
- name: get_invoice
  output:
    keep:
      patient: [id, first_name, last_name]
    sample: { id: i-0, patient: { id: p-0, first_name: Someone, last_name: Made-up, birth_date: "2000-01-01" } }
```

- `keep` est une table : une clé est le chemin d'un objet, sa valeur la liste, non vide et sans doublon, des clés que cet objet garde ; la table n'est pas vide (le schéma).
- Le chemin suit exactement les règles d'un chemin de `strip` : des clés non vides séparées par des points, relatif à chaque élément de `items` quand il est déclaré, à la réponse entière sinon. Une liste rencontrée en chemin se traverse, la suite valant pour chacun de ses éléments ; une liste à la place visée elle-même se traverse aussi, chaque élément réduit (listes de listes comprises) : un objet embarqué et une liste d'objets se traitent de la même façon. Un segment n'est jamais un indice.
- À la place visée, un objet ne garde que les clés listées, dans l'ordre de l'objet reçu ; une clé listée et absente n'est pas ajoutée. Une valeur `null` reste telle quelle, de même qu'un élément `null` d'une liste.
- Toute autre valeur à la place visée, un texte, un nombre, un booléen, ou un élément de liste qui n'est ni un objet ni `null`, **fait échouer l'appel** (`keep_not_an_object`, `ServeError` côté Python), sans jamais dire la valeur : un garde-fou de donnée personnelle échoue fermé plutôt que de laisser passer une valeur qu'il ne contrôle pas.
- **L'objet nommé doit être là** (proposé le 2026-12-31, issue #356) : une clé absente, en chemin ou à la place visée, ou un scalaire en chemin, **fait échouer l'appel** (`keep_path_missing`), pour chaque élément d'une liste, sans jamais dire la valeur. Sans cela, un objet que l'éditeur renomme (`patient` devenu `client`) sortirait entier. `null`, en chemin ou à la place, et une liste vide ne portent rien : ils restent tels quels. Limite assumée : un objet que l'éditeur ajoute à côté de celui de `keep`, laissé en place ou à `null`, sort entier ; seule `projection` le retient.
- **`keep_optional`** liste les chemins de `keep` dont l'objet peut manquer selon la référence de l'éditeur (une facture sans patient) : absent, il ne fait rien échouer ; présent, il est réduit comme les autres. Pour ces chemins, un renommage ne fait rien échouer : `projection` est donc exigée, elle seule retient l'objet sous son nouveau nom, et un tel chemin est une clé de premier niveau, `projection` n'allant pas plus loin (`keep_optional_unprojected`). Un chemin que `keep` ne déclare pas est refusé (`keep_optional_unknown`, règle 32).
- **Sur une écriture, le refus arrive après l'action** : le tiers l'a déjà faite quand la réponse est jugée. Une fonction `write` ou `sensitive` qui déclare `keep` attend un hôte qui le dit à l'agent, pour qu'il ne la rejoue pas.
- **Un chemin sous un autre** (`data`, puis `data.patient`, proposé le 2026-12-31) : l'objet du dessous est réduit lui aussi, dans ce que l'objet du dessus a gardé. Il n'est admis que si l'objet du dessus le plus proche dans `keep` garde la clé qui y mène ; sinon il est refusé, et le message dit la clé à ajouter. L'imbrication réduit encore, elle n'élargit jamais : ce que l'objet du dessus retire ne revient pas. L'ordre d'écriture de la table ne change jamais le résultat : les moteurs appliquent du chemin le plus court au plus long. L'objet du dessous garde ses règles : absent, il fait échouer l'appel, même sous un objet facultatif absent ; `null` et une liste vide passent.
- Ordre d'application : `strip`, puis `keep`, puis `projection`. La réponse reçue n'est jamais modifiée sur place.
- La fabrique refuse (règle 32, [fabrique](fabrique.md)), dans cet ordre, après la règle 18 : un chemin mal formé (`keep_path_malformed`) ; un chemin sous un autre chemin de `keep` dont le plus proche ne garde pas la clé qui y mène, ou égal à un chemin de `strip` ou sous l'un d'eux, l'objet étant déjà retiré (`keep_path_overlaps`) ; une clé gardée vide ou qui porte un point (`keep_key_malformed` : une clé de l'objet, jamais un chemin) ; un chemin de `keep_optional` que `keep` ne déclare pas (`keep_optional_unknown`), ou sans `projection`, ou sous le premier niveau (`keep_optional_unprojected`). Un chemin de `strip` sous un chemin de `keep` est admis : `strip` passe d'abord.
- `keep` exige l'exemple de réponse (`keep_path_unsampled`), qu'il admet sans chemin à points de `strip` (pas de `strip_sample_unused`). Chaque chemin de `keep` y désigne au moins un objet, relatif à `items` et à travers les listes comme à l'exécution, et aucune autre valeur qu'un objet ou `null` (`keep_path_absent`) ; chaque clé gardée apparaît dans au moins un objet désigné (`keep_key_unsampled` : une faute de frappe sur une clé gardée la ferait disparaître sans bruit). Les adresses de l'exemple se jugent comme pour `strip` (`strip_sample_foreign_address`). Ces refus sont une garde de la fabrique seulement.
- `output.file` exclut `keep` comme les autres formes d'`output` (`file_output_not_alone`). Le profil Custom API l'admet comme `strip` et lui applique la même règle (sa forme ; l'exemple n'est pas exigé d'une définition).
- **Sortie TypeScript** : `keep` passe tel quel, une table chemin → liste (`output: { keep: { "patient": ["id", "first_name", "last_name"] } }`) ; le contrat est `Output.keep` de `ts/src/types.ts`, `Readonly<Record<string, readonly string[]>>` ; `keep_optional` sort en `keepOptional`. Les cas communs (`connectors/_cases/keep.yaml`, sortis en `ts/src/keep-cases.ts`, exposés sous `@otomata_tech/connectors/keep-cases`) disent, sur des réponses simulées, ce que l'agent reçoit ou le refus de l'appel ; la lib Python les joue contre son moteur (`tests/test_keep_cases.py`).
- **Compatibilité** : un oto-core qui ne lit pas encore `keep` refuse à la déclaration une clé d'`output` qu'il ne connaît pas, et avec elle toute la déclaration de l'hôte. L'épingle d'une description qui s'en sert monte donc avec celle d'un oto-core qui l'applique. De même pour un chemin sous un autre : un oto-core qui ne l'applique pas encore le refuse à la déclaration (`keep_path_overlaps`), rien ne sort.

**Ce qui se retire.** Le secret de signature d'un webhook, l'adresse d'un enregistrement d'appel, d'une photo, d'un lien de signature ou d'un pixel de suivi, et toute adresse ouverte sans connexion se retirent par `output.strip` ; le client écrit à la main retire de même. Un fichier que l'agent doit pouvoir passer à une autre fonction se rend par une fonction à sortie fichier ([fichiers](fichiers.md)).

### Contrôles

Règles 18, 19 et 32 de la [fabrique](fabrique.md). Le test du schéma fait refuser, pour `strip`, huit variantes : liste vide, chemin vide, à point en tête, en fin, à segment vide, réduit à un point, en double, `strip` qui n'est pas une liste ; et un schéma de sortie ouvert ou sans propriétés.

## Décisions et alternatives écartées

- **Une option par chemin qui exige l'objet, au lieu de l'exiger par défaut** (issue #356) : écarté ; l'oublier laisserait sortir l'objet renommé sans bruit, alors qu'oublier `keep_optional` fait échouer l'appel, ce qui se voit. Aucune description ne déclarait encore `keep`.
- **Refuser tout chemin sous un autre** (règle d'origine, issue #350) : abandonné le 2026-12-31 ; quand la réponse est emballée (`data`), on ne pouvait pas borner à la fois l'enregistrement et l'objet qu'il embarque, et `projection` ne va pas plus loin que le premier niveau.
- **Admettre tout chemin sous un autre, l'objet du dessus gardant d'office la clé qui y mène** : écarté ; la liste du dessus ne dirait plus tout ce qui sort.
- **Exiger `projection` avec `keep`** (issue #356) : écarté comme règle, il faudrait lister tout le premier niveau ; exigé avec `keep_optional`, où rien d'autre ne retient un objet renommé.
- **Un objet facultatif sous le premier niveau** (`visit.patient`) : écarté ; ni `keep` ni `projection` ne verrait son renommage.
- **Juger un chemin de `strip` contre un schéma de la réponse brute, ou contre `output.schema` fermé** : écarté le 2026-10-21 au profit de l'exemple de réponse, inventé, exigé seulement pour un chemin à points.
- **Un indice de liste dans un chemin de `strip`** : écarté ; une liste se traverse, `0` est une clé.
- **Étendre `projection` à des chemins, au lieu de `keep`** (proposé le 2026-12-04, issue #350) : écarté, parce qu'il faudrait lister tout le premier niveau de la réponse pour garder seulement quelques clés d'un objet embarqué, et qu'un champ de premier niveau ajouté par l'éditeur disparaîtrait sans bruit. `keep` borne un objet et laisse le reste intact.

## Sécurité et confidentialité

- L'exemple de réponse ne contient que des valeurs inventées, jamais recopiées d'une réponse réelle : la règle 19 est la garde des adresses d'un exemple ; un jeton ne se reconnaît pas à sa forme générale, la relecture reste la garde.
- Un chemin à points ignoré par un paquet d'hôte trop ancien laisserait sortir la clé visée : l'épingle d'une description qui en déclare un monte avec celle d'oto-core. `keep`, lui, est refusé à la déclaration par un oto-core qui ne le lit pas.
- `keep` échoue fermé : une valeur qui n'est pas un objet à la place visée, ou un objet absent que `keep_optional` ne nomme pas, fait échouer l'appel, et le message ne dit jamais la valeur.
- `keep` promet ceci, et rien de plus : seules les clés listées de cet objet sortent. Il ne promet pas qu'aucune donnée personnelle ne sort : un objet que l'éditeur ajoute à côté sort entier sans `projection` ; une clé gardée dont la valeur devient un objet sort avec tout ce qu'il contient ; une réponse qui est une liste, sans `items`, n'est pas taillée par `projection`.

## Écart avec le code

- Oto-core applique `items`, `strip` à points et `projection` (relu à son commit f14aa1b, `output.ts`) et refuse à la déclaration un chemin mal formé, en double, sous un autre ou une liste vide ; il ne juge pas qu'un chemin désigne une clé de la réponse (la règle 19 reste à la fabrique). Un paquet antérieur ignore sans bruit un chemin à points, ce qui laisse sortir la clé visée.
- Oto-core applique `output.keep` à partir de oto-now/oto-core#592 ; il ne refuse pas encore `keep_optional_unprojected` à la déclaration, que la fabrique refuse pour les descriptions partagées.
- La lib Python applique `items`, `strip`, `keep` et `projection` pour un hôte qui sert la description (`oto/connectors/serve.py` : `shaped`, `items_of`, `result`), jouée contre les cas communs (`tests/test_strip_cases.py`, `tests/test_keep_cases.py`) ; une page sans sa liste `items` y est refusée (`ServeError`), jamais lue vide, comme dans oto-core. Les clients écrits à la main retirent toujours ce qu'ils retirent. `output.sample` n'est lu que par la fabrique, et ne part pas dans les descriptions servies.

## Questions ouvertes

- Un `strip` de premier niveau seul n'est jugé contre rien : une faute de frappe sur la clé y passe encore. L'étendre à toute clé retirée d'une donnée sensible reste à trancher.
- `output.strip` sur un objet unique (relevé le 2026-10-08).
- Un total de la réponse que perd une liste déclarée par `items`.

## Historique

- 2026-10-21 : retirer de la sortie par un chemin à points (`output.strip`), relatif à chaque élément de `items` ou à la réponse entière, à travers les listes ; règle 18 ; une adresse signée ne sort plus jamais vers l'agent — décidé par le mainteneur.
- 2026-10-21 : l'exemple de réponse (`output.sample`), voie retenue parmi trois (un schéma de la réponse brute, un jugement contre `output.schema` fermé) : exigé dès qu'un chemin de `strip` porte un point ; valeurs inventées ; une garde de la fabrique, jamais un contrat de réponse ; règle 19 — décidé par le mainteneur, via le superviseur.
- 2026-10-23 : aucun secret ne sort vers l'agent (le secret de signature d'un webhook se retire par `output.strip`) — décidé par le mainteneur.
- 2026-11-03 : sorti de la note « Format de description » lors de son redécoupage en documents par sujet ; les résumés par connecteur sortent pour la carte du parc et l'en-tête de chaque description — décidé par le responsable produit (source : demande de rationalisation des connecteurs).
- 2026-12-04 : garder des clés d'un objet embarqué (`output.keep`), liste blanche à chemin, après `strip` et avant `projection`, échec fermé sur une valeur qui n'est pas un objet ; règle 32 ; cas communs `connectors/_cases/keep.yaml` — proposé (issue #350), à valider par le mainteneur.
- 2026-12-31 : l'objet nommé par `keep` doit être là (`keep_path_missing`), sauf `keep_optional` ; règle 32 (`keep_optional_unknown`) ; cas communs — proposé (issue #356), à valider par le mainteneur.
- 2026-12-31 : `keep_optional` exige `projection` et ne nomme qu'un objet de premier niveau (`keep_optional_unprojected`) ; ce que `keep` promet et ne promet pas — proposé (issue #356), à valider par le mainteneur.
- 2026-12-31 : un chemin de `keep` sous un autre est admis si l'objet du dessus le plus proche garde la clé qui y mène ; du chemin le plus court au plus long, quel que soit l'ordre d'écriture — proposé, à valider par le mainteneur.
