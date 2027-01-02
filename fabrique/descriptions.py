"""Lecture et contrôle des fichiers de description.

Un fichier est lu, validé contre `connectors/connector.schema.json` (chaque exemple
contre l'entrée de sa fonction), puis contre les règles que le schéma JSON ne sait
pas dire :

1. chaque argument d'entrée va à un seul endroit de `call` (chemin, query, corps,
   en-tête ou partie fichier), chaque `{param}` du chemin et chaque valeur de `query`,
   `body`, `headers` et `files` nomme un argument déclaré, un argument du chemin est requis, aucun
   argument n'est sans place (l'argument qui forme le corps entier, règle 20, a la sienne ; celui que compare
   `same_number_as`, règle 34, peut n'en avoir aucune), et le
   `request_param` d'une pagination est un argument (placé en query ou au corps, emboîté ou non) ;
2. chaque référence de `auth` (`key`, `token`, `username`, `password`, `client_id`,
   `client_secret`, `refresh_token`) nomme un champ de `credential` ; en `basic`, `username` est facultatif
   (absent, l'identifiant est vide), et nomme un champ quand il est déclaré ; en
   `oauth2_jwt_bearer`, `credential` n'a qu'un champ, secret, celui que nomme `key` (le
   fichier JSON entier de la clé du compte de service) ; en `oauth2_refresh_token`, `refresh_token`
   nomme un champ secret ;
3. un nom côté API reçoit une seule valeur : une constante de query ne reprend pas un
   nom de query (au corps, la règle 22 le dit à toute profondeur), un en-tête constant (du connecteur ou de la
   fonction) ni celui de l'authentification ni un autre en-tête, à la casse près, et
   une clé passée en query (`auth.in: query`) n'est le nom d'aucun paramètre de
   query ; chaque clé de `call.encode` nomme un argument placé en query, en corps ou
   en en-tête ;
4. chaque contrôle (`checks`, `expect`) nomme un refus de sa fonction ; `equal_sums`
   porte sur un argument liste dont les éléments déclarent les deux champs ; `same_id`
   compare un argument texte requis ;
5. la sonde, et l'identité d'un `oauth2_user` lue par une fonction, nomment une
   fonction de lecture du connecteur, appelée par `call`, sans argument requis ; la
   fonction d'une sonde qui lit un solde (`balance`) ne déclare pas de coût (`cost`) :
   on ne paie pas pour savoir si l'on peut payer ; l'identité lue à une adresse complète exige des droits que le consentement
   demande (ses `scopes`, quand le connecteur n'a pas de niveaux ; à chaque niveau
   sinon, règle 7) ;
6. les réglages : un nom n'est déclaré qu'une fois parmi `credential`, `settings` et
   `from_token` ; le défaut d'une liste fermée en est une valeur ; un gabarit d'adresse
   (`base_url`, `token_url`, `authorize_url`, `identity.url`, `revoke.url`) ne cite que des réglages déclarés (et,
   pour `base_url`, des valeurs de `from_token` et l'identité du compte, règle 8), une
   adresse libre en tête seulement, un autre réglage après `https://` seulement ; `base_urls` et `token_urls` portent
   sur une liste fermée et donnent une adresse à chacune de ses valeurs, et rien
   d'autre ; un en-tête du connecteur (`connector.headers`) peut citer un réglage `choice` ou
   `text` déclaré, jamais un réglage `url` ; tout réglage déclaré est cité, par une adresse,
   par un en-tête du connecteur ou par `call.query_settings` (règle 39) ;
7. les niveaux d'accès (`auth.access_levels`, voir docs/conception/niveaux-d-acces.md) :
   `scope_implies` est clos (un droit impliqué qui en implique d'autres les fait
   impliquer aussi par qui l'implique : lue en un pas ou par transitivité,
   l'implication dit la même chose) et chacune de ses clés est un droit d'un
   niveau ; `full` couvre chaque droit d'un niveau restreint et chaque droit exigé
   par une fonction (`full` ne filtre rien) ; l'identité du consentement et la
   sonde sont servies à chaque niveau ; `default_level` (compte de service) nomme
   un niveau déclaré ;
8. l'identité d'un compte rattaché (`account_identity`, l'identifiant du compte chez
   un tiers qui héberge les comptes de ses utilisateurs) : son nom n'est ni celui
   d'un champ de `credential`, ni d'un réglage, ni d'une valeur de `from_token` ;
   elle est citée par `base_url`, ou par chaque adresse de `base_urls`, après l'hôte
   seulement, et par aucune autre adresse ; aucun argument d'entrée, aucun nom côté
   API de `call` (paramètre du chemin, de query, de corps, en-tête), aucune constante
   ni aucun en-tête constant ne porte son nom : l'agent ne la fournit jamais ;
9. `act` suit la classe : jamais `false` sur une fonction `sensitive`, jamais `true`
   sur une fonction `read` ; absent, il vaut `false` pour `read`, `true` sinon ; `effect`
   (`send` ou `destroy`, ce que fait une fonction sensible une fois confirmée) n'est dit
   que d'une fonction `sensitive` ;
10. le signal de refus du service (une entrée de `errors` ou un refus qui porte
   `marks_account`, une condition sur le corps `body`) : un refus qui porte l'un ou
   l'autre a un statut pour `when`, jamais une condition en texte ; un statut 2xx
   exige une condition sur le corps (sinon chaque succès serait un refus) ; un 403
   sans condition sur le corps ne marque jamais `credential_rejected` (un droit
   manquant n'est pas une clé refusée), ni un 429 sans condition `quota_exhausted`
   (un débit dépassé n'est pas un crédit épuisé) ; une entrée qui marque le compte
   n'est pas rejouable ; dans une même table, une entrée à condition ne vient pas
   après une entrée sans condition qui partage un de ses statuts (elle ne serait
   jamais lue) ; une condition sur le corps entier (`body: { text }`, 1 à 64 caractères
   ASCII sans blanc au bord) ne vaut que d'un refus de fonction, sous un statut 2xx, avec
   `output.file` en `from: body`, et ne marque pas le compte ;
11. le délai propre à une fonction (`timeout_s`) remplace celui du connecteur pour
   chacun de ses appels, plus court ou plus long ; il n'est jamais égal au délai du
   connecteur (déclaré, ou 30 s par défaut) : il ne dirait rien ;
12. le coût (`cost`) : `items` et `times` (`per: item`) nomment deux arguments
   distincts de l'entrée, des listes (`type: array`) requises d'au moins un élément
   (`minItems` d'un ou plus), de sorte que le pire cas se calcule toujours, jamais
   nul ni deviné ; une fonction paginée ne coûte ni à l'élément ni à la quantité
   relue (`settle`) : chaque page est une requête, et une quantité lue dans une seule
   réponse ne dirait pas celle de l'appel ; plusieurs unités (`units`) : chaque unité
   est nommée une fois ; un pire cas tiré d'un argument (`worst.argument`) nomme un
   entier de l'entrée (`type: integer`), borné (`minimum` d'un ou plus, `maximum`), de
   sorte que le pire cas d'une unité soit toujours un entier d'au moins un ; une
   fonction à plusieurs unités n'est ni paginée ni asynchrone (`async`) ;
13. le travail asynchrone (`async`) : `collect` nomme une autre fonction de lecture du
   connecteur, appelée par `call`, qui n'est pas elle-même asynchrone ; `job_id.to`
   en est le seul argument requis (la relève se fait sans rien d'autre que
   l'identifiant du travail) ; quand le coût se règle (`settle`), la quantité se lit
   dans les réponses de la relève : elle n'est pas paginée et ne déclare pas de
   `settle` à elle ; le délai de relève (`within_s`, exigé par le schéma dans ce cas,
   sauf `no_deadline` quand la référence de l'éditeur dit qu'un travail n'a pas
   d'échéance) est plus long que le délai de la soumission, quand il est déclaré ;
14. les fichiers (`call.files`, une partie d'un corps multipart par argument qui
   porte l'identifiant d'un fichier en transit de l'appelant) : la méthode envoie un
   corps (`POST`, `PUT`, `PATCH`) ; la fonction n'est pas paginée ; chaque argument
   fichier est un texte (`type: string`), jamais encodé ; un nom de partie fichier
   n'est ni un nom de `body` ni une constante de corps (une partie, une valeur) ;
15. la donnée personnelle (`personal`) : dans l'entrée, sur une propriété seulement,
   jamais à la racine, et toujours `true` ; jamais dans le schéma de la sortie, où elle
   ne voudrait rien dire. L'hôte ne journalise pas sa valeur ;
16. le poids d'une valeur (`cost.weights`, à la place de `times`) : `field` nomme un
   champ de chaque élément de `items`, requis dans l'élément, une liste d'au moins un
   élément aux valeurs uniques, dont les valeurs admises (`enum`) sont exactement les
   clés de la table de poids : une valeur sans poids est refusée par le schéma
   d'entrée, avant l'appel, jamais comptée pour rien, et un poids ne vaut que pour une
   valeur admise ;
17. le fichier rendu (`output.file`) : il exclut `items`, `strip`, `keep`, `projection` et
   `schema` (`file_output_not_alone` : un fichier est toute la sortie), une pagination, `async` et le rôle de
   relève d'un travail asynchrone ; `path` est exigé avec `url`, `base64` et `base64url`, refusé avec
   `body`, `name.path` aussi (un corps binaire n'a pas de JSON) ; `auth` ne vaut qu'avec
   `from: url` (`file_auth_not_url`), `origin` qu'avec `auth: account` (`file_origin_not_account`), et c'est
   `https://` suivi d'un nom d'hôte exact (`file_origin_malformed`) ; `within` qu'avec `base64` ou `base64url` (`file_within_source`) ; `name.header` qu'avec `body` ou `url` ; le gabarit du nom ne cite que des
   arguments requis de l'entrée et finit par une extension déclarée, ou par `{file_name}` ; aucun type
   déclaré n'est un type qu'un navigateur rend en page ou exécute (HTML, SVG, XML,
   JavaScript), sauf `text/html` pour `txt`, jamais en premier, avec `from: body` et sous une session à `closed_page`
   (règle 37) : le fichier reste un `.txt` rangé en `text/plain` ; `fallback_encoding` ne vaut qu'avec `from: body` et des
   types `txt`, `csv` ou `md` ; `expect` est refusé avec `from: body`. `from: json` (la réponse JSON, ou sa branche au chemin
   facultatif `path`, écrite en JSON) a son type, `application/json` : `types` est refusé (`file_json_types`) ; son
   nom est le gabarit seul, qui finit par `.json` (`file_json_name`) ; `max_bytes` va jusqu'à 4 Mo, 4 194 304
   octets, le défaut (`file_json_max_bytes`). `from: text` (décidé le 2026-12-15, la réponse JSON ou sa branche au
   chemin facultatif `path`, une chaîne écrite telle quelle en UTF-8) déclare des types de texte seulement, `text/*` ou
   `application/json` (`file_text_types`) ; `max_bytes` va jusqu'à 4 Mo, le défaut (`file_text_max_bytes`) ; son nom
   suit les règles communes, `name.header` excepté. Le gabarit du nom peut finir par l'argument `{file_name}` au lieu d'une
   extension écrite (décidé le 2026-12-03, issue #332) : un nom que l'agent recopie de la réponse d'une autre
   fonction, quand la réponse du fichier ne le dit pas, après un préfixe constant seulement, qui ne cite aucun argument
   (`file_name_prefix_not_constant`) ; cet argument est requis (`file_name_optional`), un texte
   (`file_name_not_text`), borné par `maxLength` (`file_name_unbounded`), de 255 au plus (`file_name_too_long`) ; sa
   place est le nom du fichier (règle 1). Les codes sont ceux des cas communs (`connectors/_cases/file.yaml`),
   jugés avant les autres refus de la règle, dans cet ordre. La forme (extensions, types MIME sans paramètre,
   `max_bytes` de 1 octet à 50 Mo, `types` exigé hors `from: json`) est celle du schéma. Une fonction longue
   (`background`, règle 21) rend un fichier comme un appel synchrone : le fichier vient du même appel ;
18. retirer de la sortie (`output.strip`) : chaque entrée est un chemin, des clés non vides séparées par des points
   (`strip_path_malformed`), déclaré une fois (`strip_path_twice`), jamais sous un autre chemin de la liste, qui le
   retire déjà en entier (`strip_path_overlaps`). Le schéma dit déjà la forme et le doublon ; la règle les redit
   avec leur code, le même que celui des cas communs (`connectors/_cases/strip.yaml`) ;
19. l'exemple de réponse (`output.sample`), une garde de la fabrique seulement : exigé dès qu'un chemin de `strip`
   porte un point (`strip_path_unsampled`), refusé sinon, sauf quand `keep` est déclaré (`strip_sample_unused`, règle
   32) ; il ne contient que des valeurs inventées, aucune adresse (`scheme://hôte`, courriel) hors des domaines
   réservés aux tests — `.test`, `.example`, `.invalid`, `localhost`, `example.com`, `.net`, `.org` — ni
   identifiants dans une adresse (`strip_sample_foreign_address`, le message dit où, jamais la valeur) ; chaque chemin de `strip` y désigne une
   clé, dans au moins un élément, relatif à `items` et à travers les listes comme à l'exécution
   (`strip_path_absent`). L'exemple ne sort ni en TypeScript ni en Python : ni contrat de réponse, ni validation à
   l'exécution, ni documentation, ni source de types ;
20. le corps entier (`call.body` qui nomme un argument au lieu d'une table) : l'argument est déclaré
   (`body_argument_unknown`) ; c'est un objet strict, `type: object`, `additionalProperties: false` ou, à sa racine
   seulement, des clés libres toutes donnée personnelle, exactement `{type: string, personal: true}` (un texte) ou
   `{type: [string, number, boolean], personal: true}` (une valeur simple), des `properties` déclarées, au moins une,
   sans `patternProperties` (`body_argument_not_strict`) : jamais un sac libre ;
   il est requis (`body_argument_optional`) ; la méthode envoie un corps, jamais `GET` (`body_argument_method`) ;
   il ne va nulle part ailleurs, ni chemin, ni query, ni en-tête, ni partie fichier (`body_argument_elsewhere`) ;
   `encode` ne le nomme pas (`body_argument_encoded`) ; rien d'autre n'entre au corps, ni constante de corps ni
   partie fichier (`body_argument_not_alone`) ; la fonction n'est pas paginée (`body_argument_paginated`). Ce que
   l'hôte envoie est l'objet validé, tel quel, en JSON. Les codes sont ceux des cas communs
   (`connectors/_cases/body.yaml`) ;
21. la fonction longue (`background: true`, que l'hôte exécute en tâche de fond et dont il rend aussitôt un identifiant
   de travail) : elle déclare son propre délai, `timeout_s`, celui de l'appel lui-même, file non comprise
   (`background_no_timeout` ; la règle 11 vaut telle quelle) ; elle n'est pas asynchrone (`background_async` : un
   travail que tient le tiers a sa relève) ; elle n'est la relève d'aucun travail asynchrone (`background_collect`) ;
   elle n'est pas paginée (`background_paginated`). Les codes sont ceux des cas communs
   (`connectors/_cases/background.yaml`), jugés dans cet ordre ; `class`, `act`, `confirm`, `cost` et `output.file` ne
   changent pas ;
22. le corps emboîté (`call.body` en table dont une valeur est elle-même une table, décidé par le mainteneur le 2026-10-26) :
   une table emboîtée porte au moins une entrée (`body_nested_empty`) ; aucun chemin n'est à la fois constant
   (`constants.body`) et argument, ni l'un sous l'autre : la table et la constante ne se rejoignent que par des objets
   des deux côtés (`body_key_twice`, au premier niveau comme au-dessous) ; un corps multipart (`files`) n'a pas de table
   emboîtée, ses parties sont des textes (`body_nested_multipart`). Ce que l'hôte envoie : la constante du corps, puis
   chaque argument donné à son chemin, les objets parents créés au besoin, un argument absent ne créant rien. Les codes
   sont ceux des cas communs (`connectors/_cases/nested_body.yaml`), jugés dans cet ordre.
23. le corps en liste (`call.body_list: true`, décidé par le responsable produit le 2026-11-11) : le corps construit, en
   table, emboîté ou entier, part seul élément d'une liste JSON. La fonction a un corps (une table non vide, l'argument
   du corps entier ou une constante du corps : `body_list_without_body`), une méthode qui en envoie un, jamais `GET`
   (`body_list_method`), et pas de partie fichier, dont le corps est multipart (`body_list_multipart`). Les codes sont
   ceux des cas communs (`connectors/_cases/list_body.yaml`), jugés dans cet ordre ;
24. le préfixe réservé (décidé par le mainteneur le 2026-11-19) : ni le nom ni l'espace d'un connecteur partagé ne
   commencent par `custom_`, le préfixe des définitions Custom API d'une organisation (docs/conception/custom-api.md) :
   aucune ne rencontre le catalogue. Jugée sur `connectors/<nom>/connector.yaml` seulement (`check`) ;
25. les accès (`connector.accesses`, un connecteur qui s'ouvre par plusieurs, voir docs/conception/compte.md,
   « Plusieurs accès ») : chaque accès a un nom à lui, et un seul au plus est d'origine (`original`), à clé saisie ; les règles 2, 3, 5, 6, 7 et 8, qui lisent `auth`,
   `credential` ou `modes`, sont jugées pour chaque accès, sur le connecteur tel que cet accès le voit (ses `auth`,
   `credential` et `modes` à la place de `accesses`) : la sonde et chaque fonction servent à chaque accès ;
26. le profil hôte (docs/conception/profil-hote.md, décidé par Alexis le 2026-11-22) : un connecteur partagé
   ne porte ni `auth.kind: host_delegated` (le jeton vient de l'hôte qui exécute, pour l'API d'un hôte décrite en
   OpenAPI) ni `confirm.by: host` (les deux temps de l'API elle-même) : ces formes n'appartiennent qu'à la définition
   que le profil hôte tire d'un document OpenAPI (`oto.connectors.custom_api.host`). Jugée sur
   `connectors/<nom>/connector.yaml` seulement (`check`), accès compris ;
27. le code réservé (docs/conception/refus-de-connexion.md, 2026-11-24) : aucun refus d'un connecteur partagé, ni dans
   la table `errors` ni dans les `refusals` d'une fonction, ne s'appelle `not_enabled`, le refus « connexion requise »
   de la plateforme ; un refus du service tiers prend le préfixe `upstream_` (`upstream_not_enabled`). Jugée sur
   `connectors/<nom>/connector.yaml` seulement (`check`).
28. la lecture libre (`free_read: true`, 2026-11-25) : une lecture gratuite chez le tiers et sans effet, ni chez lui ni
   chez nous, qu'un hôte peut exécuter sans demander l'accord à chaque appel. Refusée à une fonction écrite à la main
   (`free_read_handwritten`), d'une autre classe que `read` (`free_read_not_read`), qui déclare `act: true`
   (`free_read_acts`), un coût (`free_read_cost`), `background` (`free_read_background`) ou `async`
   (`free_read_async`), d'une autre méthode que `GET` (`free_read_method`), qui envoie un corps (`free_read_body`), ou
   paginée sur un connecteur qui déclare `quota` ou `rate_limit` (`free_read_paginated_quota`). Jugée dans cet ordre,
   avant les autres règles de la fonction (`fabrique/free_read.py`) ;
29. le fichier dans un corps JSON (`call.inline_files`, décidé le 2026-12-03, issue #327) : chaque argument que la table nomme est
   placé au corps, dans la table (emboîtée ou non) ou en corps entier, jamais seulement en query, en en-tête ou dans le
   chemin (`inline_file_not_placed`) ; la fonction n'a pas de partie fichier, dont le corps est multipart
   (`inline_file_multipart`) ; la méthode envoie un corps (`POST`, `PUT`, `PATCH` : `inline_file_method`) ; la fonction
   n'est pas paginée (`inline_file_paginated`) ; l'argument est un identifiant (`type: string`) ou une liste
   d'identifiants bornée (`type: array`, `items: {type: string}`, `maxItems`), qu'`encode` ne nomme pas
   (`inline_file_argument_type`) ; le gabarit `item` n'est pas vide, porte `{base64}` exactement une fois, et chacune de
   ses valeurs texte est une constante sans marqueur ou exactement `{name}`, `{type}` ou `{base64}`
   (`inline_file_template`) ; l'élément de tête `first`, facultatif, nomme un texte requis, dont c'est la seule place
   (règle 1), devant une liste de fichiers requise, dans un gabarit qui porte `{value}` exactement une fois
   (`inline_file_first`) ; `max_bytes` va de 1 à 26 214 400, pour chaque argument et pour leur
   total (`inline_file_max_bytes`). Les codes sont ceux des cas
   communs (`connectors/_cases/inline_file.yaml`), jugés dans cet ordre. L'argument qui forme le corps entier n'y est pas
   un objet strict (règle 20) : le corps est l'objet que bâtit son gabarit ;
30. le corps multipart/related (`call.multipart: related`, décidé le 2026-12-03, issue #333) : la table `body` et ses
   constantes forment la première partie, en JSON (`application/json; charset=UTF-8`), le fichier la seconde, à son
   type. Le drapeau accompagne `call.files` (`multipart_without_files`), qui y porte exactement un fichier
   (`multipart_related_file_count`), dont l'argument est requis (`multipart_related_file_optional`) : la requête a
   toujours ses deux parties. La règle 14 vaut telle quelle (méthode, pagination, argument). Les codes sont ceux des cas
   communs (`connectors/_cases/multipart_related.yaml`), jugés dans cet ordre ;
31. le message construit (`call.message`, décidé le 2026-12-03, issue #333) : un message RFC 5322 que l'hôte compose à
   partir d'arguments et pose au corps JSON en base64url, au chemin `at`. Le corps est une table, sans argument entier,
   partie fichier, fichier dans le corps ni corps en liste (`message_body_form`) ; `at` ne rencontre la table ni la
   constante du corps que par des objets (`message_place`) ; la méthode envoie un corps (`message_method`) ; la fonction
   n'est pas paginée (`message_paginated`) ; chaque champ nomme un argument de son type (`message_argument_type`) ;
   `max_bytes` va avec `attachments`, de 1 à 26 214 400 (`message_max_bytes`). Les codes sont ceux des cas communs
   (`connectors/_cases/message.yaml`), jugés dans cet ordre (`fabrique/message.py`). La place d'un argument du message
   est ce message (règle 1) ;
32. garder des clés d'un objet embarqué (`output.keep`, proposé le 2026-12-04, issue #350, à valider par le
   mainteneur) : une table d'un chemin d'objet à la liste des clés que cet objet garde. Chaque chemin suit la forme de
   ceux de `strip`, des clés non vides séparées par des points (`keep_path_malformed`) ; il n'est ni sous un autre
   chemin de `keep`, ni égal à un chemin de `strip` ou sous l'un d'eux, l'objet étant alors déjà réduit ou retiré
   (`keep_path_overlaps`) ; une clé gardée n'est pas vide et ne porte pas de point (`keep_key_malformed`). Les codes sont
   ceux des cas communs (`connectors/_cases/keep.yaml`), jugés dans cet ordre, après la règle 18 ; le schéma dit déjà la
   forme, une liste non vide aux clés uniques et une table non vide. L'exemple de réponse, garde de la fabrique
   seulement (comme la règle 19, et après elle) : `keep` l'exige (`keep_path_unsampled`) ; chaque chemin de `keep` y
   désigne un objet ou une liste d'objets, relatif à `items` et à travers les listes comme à l'exécution, et aucune
   autre valeur qu'un objet ou `null` (`keep_path_absent`) ; chaque clé gardée apparaît dans au moins un objet désigné
   (`keep_key_unsampled`, une faute de frappe). Ce que l'hôte sert : `strip`, puis `keep`, puis `projection` ; une
   valeur qui n'est ni un objet, ni une liste, ni absente, ni `null` à la place désignée fait échouer l'appel
   (`keep_not_an_object`) ;
33. les barres obliques d'un argument du chemin (`call.path_slashes`, docs/conception/chemin-d-une-requete.md) : la table ne nomme que des
   arguments du chemin, chacun `kept` (un chemin, ses segments encodés un par un), `encoded` (un seul segment, pour un service qui
   le documente) ou `refused` (`%` et la barre inverse admis, jamais `/`). Sans
   elle, une valeur qui en porte une est refusée avant l'envoi, comme le vide, `.`, `..`, `%`, une barre oblique
   inverse et un caractère de contrôle (`oto.tools.common.path_segment`) ;
34. lire avant de demander l'accord (`confirm.reads`, docs/conception/format-de-description.md, proposé le 2026-12-28) :
   une fonction sensible nomme des lectures `GET` de son connecteur, sans coût facturé, fichier, `background` ni `async`, leur
   donne tous leurs arguments requis et montre ou exige un champ de chacune ; les codes sont ceux des cas communs
   (`connectors/_cases/confirm_reads.yaml`, `fabrique/confirm_reads.py`) ;
35. des comptes jamais partagés (`accounts_never_shared: true`, docs/conception/compte.md, proposé le 2026-12-28) : chaque
   accès s'ouvre par chaque personne pour elle-même (`byo_user`, ou `platform` avec un consentement `oauth2_user` ou un
   compte rattaché, `account_identity`), jamais en `byo_org` ;
36. dire ce qui part (`send`, `sends`, `send_limits`, docs/conception/format-de-description.md, proposé le 2026-12-29) : une
   fonction sensible dit si elle envoie quelque chose à quelqu'un, toujours sur un connecteur aux comptes jamais partagés, ou hébergé avec `send_limits` ;
   `send`, plafonné par `send_limits`, ne va qu'avec un compte hébergé, où `sends: true` ne va alors pas ; les codes
   sont ceux des cas communs (`connectors/_cases/sends.yaml`, `fabrique/sends.py`) ;
37. la connexion par session (`auth.kind: session_login`, docs/conception/compte.md, « La connexion par session ») :
   `login_path` est un chemin fixe, sans segment `.` ni `..` ; `login` et `password` nomment deux champs différents du
   compte, jamais tenus par l'hôte, le second secret ; `in: cookie` ; `session.pattern` s'écrit `^NOM=[classe]+$` ou
   `{n,m}` ; `expires_in.default` va de 300 à 3600 ; `closed_page`, 3 à 80 caractères ASCII visibles ; l'hôte de l'adresse ne dépend d'aucun réglage ; à côté, ni
   `account_identity`, ni `marks_account` (dans `errors` ou un refus), ni `probe.balance` (seule une connexion refusée marque le compte), ni `output.file` en `auth: account`, ni
   chemin d'appel à segment `.`, `..` ou `%`, qui enverrait le cookie ailleurs. Réservée aux connecteurs partagés :
   le profil Custom API refuse la sorte entière ;
38. les conditions du service (`connector.terms`, docs/conception/format-de-description.md, « Les conditions du service ») :
   `{ url, checked_on }`, une adresse `https` au domaine simple, sans identifiants, port, fragment ni paramètre de suivi,
   300 caractères au plus, et le jour de sa lecture ; ou `{ none: open_data | no_terms | not_found }`. Exigées d'un
   connecteur partagé ; `not_found` pour ceux de `connectors/terms_pending.yaml` seulement, qui ne fait que décroître. Les codes sont ceux des cas
   communs (`connectors/_cases/terms.yaml`, `fabrique/terms.py`). Jugée sur `connectors/<nom>/connector.yaml` seulement
   (`check`), avant le schéma.
39. un réglage du compte en query (`call.query_settings`, décidé le 2026-12-28, issue #325) : chaque paramètre nomme un
   réglage déclaré (`query_setting_undeclared`, un secret n'en est pas un), `choice` ou `text`, jamais `url`
   (`query_setting_url`), et n'est ni un argument de query, ni une constante de query, ni le paramètre de
   l'authentification (`query_setting_twice`). Les codes sont ceux des cas communs
   (`connectors/_cases/query_settings.yaml`), jugés dans cet ordre (`fabrique/query_settings.py`), pour chaque accès.
40. le message d'un refus (docs/conception/signal-de-refus.md, « La table ») ne renvoie pas à la réponse du tiers, que
   l'assistant ne reçoit pas : ni un champ de son corps, ni un en-tête (`fabrique/refusal_text.py`). Jugée sur
   `connectors/<nom>/connector.yaml`.
41. l'adresse de connexion d'un `oauth2_user` qui vient d'un réglage `url` (docs/conception/compte.md, « L'adresse de
   connexion d'un consentement ») : le réglage déclare `host`, toutes les adresses où vont le secret, le code ou un jeton
   commencent par lui, l'identité déclare `subject` et `organization`, et une valeur de `from_token` ne vient en tête de
   `base_url` que bornée par lui (`fabrique/login_address.py`). Chez un fournisseur à régions (`authorize_urls`, « Un
   fournisseur à régions »), un seul réglage `choice`, sans défaut, donne toutes les adresses, et celles du secret ont le
   même hôte ; `organization_header` n'est posé par aucune fonction. Jugée pour chaque accès, après la règle 6.
42. transférer un message (`call.message.forward`, docs/conception/corps-de-requete.md, « Transférer un message ») : un
   brouillon seulement (`message_forward_sends`), `to` requis (`message_forward_to`), jamais une réponse
   (`message_forward_reply`), les textes et les pièces bornés ensemble (`message_forward_bound`), de 1 à 20 pièces
   (`message_forward_files`), deux lectures `GET` du connecteur (`message_forward_read`) et leurs arguments
   (`message_forward_argument`). Les codes sont ceux des cas communs (`connectors/_cases/forward.yaml`), jugés dans cet
   ordre (`fabrique/forward.py`). La fonction n'est servie qu'en TypeScript.
43. un réglage lu avec la clé (`settings[].read_from`, docs/conception/compte.md, « Un réglage lu avec la clé ») : la clé est
   saisie et part en en-tête, l'hôte de l'adresse est celui que `READ_HOSTS` liste pour ce connecteur, le corps ne prend que
   des champs du credential, et un seul réglage se lit (`fabrique/setting_read.py`). Jugée pour chaque accès.

44. ce qu'un consentement envoie au fournisseur (`no_scopes`, `token_headers`, `identity.introspect`,
   docs/conception/compte.md, « Ce que le fournisseur veut recevoir ») : les codes sont ceux des cas communs
   (`connectors/_cases/consent.yaml`), jugés dans cet ordre (`fabrique/consent_forms.py`), pour chaque accès.

Les règles 1 à 5, 9 à 11, 15, 18, 20, 22, 23, 32 (sa forme) et 33 vivent dans la lib (`oto/connectors/rules/`), une seule copie, que le profil Custom
API applique aussi à la définition d'une organisation ; ce module les applique et les réexporte. La règle 37 y vit aussi, pour le
moteur Python, sans servir au profil.

Un fichier fautif lève `DescriptionError`, qui nomme le fichier, la fonction et la
règle : la fabrique ne génère alors rien.
"""
from __future__ import annotations

import json
import pathlib
import re
from dataclasses import dataclass

import yaml
from jsonschema import Draft202012Validator

# Les règles dont le profil Custom API a besoin vivent dans la lib, une seule copie (`oto/connectors/rules/`) : la
# fabrique les applique d'ici, et les réexporte pour ses autres modules.
from oto.connectors.rules.body import (BODY_REFUSALS, FREE_SIMPLE_KEYS, FREE_TEXT_KEYS, LIST_BODY_REFUSALS,  # noqa: F401
                                       NESTED_BODY_REFUSALS, NO_BODY_METHODS, PATH_PARAM, PLACES, argument_table,
                                       body_argument, body_argument_refusal, body_entries, body_list_refusal,
                                       body_table_refusal, free_keys, strict_object)
from oto.connectors.rules.checks import (AUTH_REFERENCES, DEFAULT_TIMEOUT_S, FILE_NAME_ARGUMENT,  # noqa: F401
                                         FILE_NAME_AT_END, KEEP_REFUSALS, SCHEMA_KEYWORDS, SCHEMA_LISTS, SCHEMA_MAPS, STRIP_REFUSALS, DescriptionError, _auth_header, _auth_query,
                                         _personal_marks, act, check_act, check_arguments, check_auth, check_checks,
                                         check_constants, check_personal, check_probe, check_signals, check_timeout,
                                         keep_refusal, named_by_argument, strip_refusal)

from oto.connectors.rules.session_login import check_session_login, names_closed_page
from oto.connectors.rules.text_encoding import fallback_encoding_problem
from oto.connectors.custom_api.profile import PREFIX as CUSTOM_API_PREFIX
from .confirm_reads import check_confirm_reads
from .sends import check_sends
from .free_read import check_free_read
from .forward import check_forward
from .message import check_message
from .query_settings import check_query_settings, query_settings
from .consent_forms import check_consent_forms
from .setting_read import check_setting_read
from .login_address import auth_urls_by_setting, check_login_address
from .logo import LogoError, logo_of
from .refusal_text import check_refusal_texts
from .terms import check_pending, check_terms, load_pending
from oto.connectors.engine.accesses import merged

REPO = pathlib.Path(__file__).resolve().parent.parent
CONNECTORS = REPO / "connectors"
SCHEMA_PATH = CONNECTORS / "connector.schema.json"

# Les méthodes qui envoient un corps multipart.
FILE_METHODS = ("POST", "PUT", "PATCH")
# Ce qui précède l'identité d'un compte dans une adresse : le schéma et l'hôte (ou une adresse libre en tête), puis `/`.
AFTER_HOST = re.compile(r"^(https://[^/{}]+|\{[a-z][a-z0-9_]*\})/")


# Les refus de la règle 21, les mêmes des deux côtés (cas communs `connectors/_cases/background.yaml`), dans l'ordre où
# ils se jugent.
BACKGROUND_REFUSALS = ("background_no_timeout", "background_async", "background_collect", "background_paginated")


def background_refusal(function: dict, functions: list[dict]) -> tuple[str, str] | None:
    """Le premier défaut d'une fonction longue (`background: true`), `(code, raison)`, ou `None` : la règle 21, parmi les
    fonctions de son connecteur (une relève se lit sur la fonction qui soumet), que les cas communs rejouent."""
    if function.get("background") is not True:
        return None
    if "timeout_s" not in function:
        return ("background_no_timeout", "declares its own timeout_s, the delay of the call itself, queue not included")
    if "async" in function:
        return ("background_async", "is not asynchronous: a job the vendor holds has its collect, the host holds none")
    submitter = next((f["name"] for f in functions if (f.get("async") or {}).get("collect") == function["name"]), None)
    if submitter is not None:
        return ("background_collect", f"collects the asynchronous job of {submitter!r}, which the vendor holds")
    if "pagination" in function:
        return ("background_paginated", "is not paginated: one call, one answer")
    return None


@dataclass(frozen=True)
class Description:
    path: pathlib.Path
    data: dict
    # Le `logo.png` du dossier, en base64 (`fabrique/logo.py`) ; `None` sans fichier.
    logo: str | None = None

    @property
    def name(self) -> str:
        return self.data["connector"]["name"]


def schema() -> dict:
    return json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))


def _relative(path: pathlib.Path) -> str:
    try:
        return str(path.relative_to(REPO))
    except ValueError:
        return str(path)


def check_schema(data: dict, where: str) -> None:
    """Le schéma du format, puis chaque exemple contre l'entrée de sa fonction."""
    errors = sorted(Draft202012Validator(schema()).iter_errors(data), key=lambda e: list(e.absolute_path))
    if errors:
        first = errors[0]
        at = "/".join(str(p) for p in first.absolute_path) or "(root)"
        raise DescriptionError(f"{where}: does not match the description schema at {at}: {first.message}")
    for function in data["functions"]:
        validator = Draft202012Validator(function["input"])
        for example in function["examples"]:
            error = next(iter(validator.iter_errors(example["input"])), None)
            if error is not None:
                raise DescriptionError(
                    f"{where}: function {function['name']}: example {example['title']!r} "
                    f"does not match its input: {error.message}"
                )


def check_background(data: dict, function: dict, where: str) -> None:
    """Règle 21 : une fonction longue a son propre délai, et n'est ni asynchrone, ni une relève, ni paginée."""
    refusal = background_refusal(function, data["functions"])
    if refusal is not None:
        code, reason = refusal
        raise DescriptionError(f"{where}: function {function['name']}: background: {code}: {reason}")


def _check_cost_list(function: dict, key: str, where: str) -> None:
    """Un argument que le coût compte : une liste requise, d'au moins un élément."""
    argument = function["cost"][key]
    schema = function["input"]["properties"].get(argument)
    if schema is None:
        raise DescriptionError(f"{where}: function {function['name']}: cost.{key} names {argument!r}, which is not an input argument")
    listed = schema.get("type") == "array" and isinstance(schema.get("minItems"), int) and schema["minItems"] >= 1
    if not listed or argument not in function["input"].get("required", []):
        raise DescriptionError(
            f"{where}: function {function['name']}: cost.{key} {argument!r} must be a required list argument "
            "(type: array, minItems 1 or more), so that the worst case is never zero nor guessed"
        )


def _check_cost_weights(function: dict, where: str) -> None:
    """Règle 16, le poids d'une valeur : le champ qui porte les valeurs est, dans chaque élément de `items`, une liste requise
    d'au moins un élément, aux valeurs uniques, dont les valeurs admises sont exactement les clés de la table."""
    cost = function["cost"]
    field = cost["weights"]["field"]
    element = function["input"]["properties"][cost["items"]].get("items")
    prefix = f"{where}: function {function['name']}: cost.weights.field {field!r}"
    if not isinstance(element, dict) or not isinstance(element.get("properties"), dict) or field not in element["properties"]:
        raise DescriptionError(f"{prefix} must be a property of each element of {cost['items']!r} (an object schema)")
    schema = element["properties"][field]
    listed = (schema.get("type") == "array" and isinstance(schema.get("minItems"), int) and schema["minItems"] >= 1
              and schema.get("uniqueItems") is True)
    if not listed or field not in element.get("required", []):
        raise DescriptionError(
            f"{prefix} must be a required list of each element (type: array, minItems 1 or more, uniqueItems: true), "
            "so that each element counts at least one weight, each value once"
        )
    allowed = schema.get("items", {}).get("enum") if isinstance(schema.get("items"), dict) else None
    table = set(cost["weights"]["values"])
    if not isinstance(allowed, list) or not all(isinstance(v, str) for v in allowed) or set(allowed) != table:
        raise DescriptionError(
            f"{prefix}: its allowed values (items.enum, texts) must be exactly the keys of cost.weights.values "
            f"({', '.join(sorted(table))}), so that a value without a weight is refused before the call"
        )


def _check_cost_units(function: dict, where: str) -> None:
    """Règle 12, plusieurs unités : chacune nommée une fois ; un pire cas tiré d'un argument nomme un entier de l'entrée,
    borné d'un ou plus à un maximum ; ni pagination ni travail asynchrone."""
    name = function["name"]
    units = [entry["unit"] for entry in function["cost"]["units"]]
    twice = sorted({unit for unit in units if units.count(unit) > 1})
    if twice:
        raise DescriptionError(f"{where}: function {name}: cost.units names {', '.join(twice)} more than once")
    for entry in function["cost"]["units"]:
        worst = entry["worst"]
        if not isinstance(worst, dict):
            continue
        argument = worst["argument"]
        schema = function["input"]["properties"].get(argument)
        prefix = f"{where}: function {name}: cost.units {entry['unit']}: worst.argument {argument!r}"
        if schema is None:
            raise DescriptionError(f"{prefix} is not an input argument")
        bounded = (schema.get("type") == "integer" and isinstance(schema.get("minimum"), int) and schema["minimum"] >= 1
                   and isinstance(schema.get("maximum"), int))
        if not bounded:
            raise DescriptionError(
                f"{prefix} must be an integer argument bounded by a minimum of 1 or more and a maximum "
                "(type: integer, minimum, maximum), so that the worst case is never zero nor unbounded"
            )
    for key in ("pagination", "async"):
        if key in function:
            raise DescriptionError(
                f"{where}: function {name}: a cost in several units (cost.units) is read in the one response of one "
                f"request: not on a function with {key}"
            )


def check_cost(function: dict, where: str) -> None:
    """Règle 12 : le coût à l'élément compte des listes requises et non vides, distinctes ; ni l'élément ni la quantité
    relue sur une fonction paginée ; plusieurs unités, chacune une fois, sur une seule requête. Les valeurs pesées dans
    chaque élément sont la règle 16."""
    cost = function.get("cost")
    if cost is None:
        return
    name = function["name"]
    if "units" in cost:
        _check_cost_units(function, where)
    if cost["per"] == "item":
        _check_cost_list(function, "items", where)
        if "weights" in cost:
            _check_cost_weights(function, where)
        if "times" in cost:
            if cost["times"] == cost["items"]:
                raise DescriptionError(f"{where}: function {name}: cost.times names the items argument {cost['items']!r} again")
            _check_cost_list(function, "times", where)
    if "pagination" in function and (cost["per"] == "item" or "settle" in cost):
        raise DescriptionError(
            f"{where}: function {name}: a paginated function costs per request or per page, without settle: "
            "each page is a request, and one response does not tell the quantity of the call"
        )


def check_async(data: dict, function: dict, where: str) -> None:
    """Règle 13 : la relève d'un travail asynchrone est une autre lecture du connecteur, appelable avec l'identifiant du
    travail seul ; une quantité réglée se lit dans ses réponses, dans le délai de relève."""
    declared = function.get("async")
    if declared is None:
        return
    name = function["name"]
    collect = next((f for f in data["functions"] if f["name"] == declared["collect"]), None)
    if collect is None or collect is function:
        raise DescriptionError(f"{where}: function {name}: async.collect names {declared['collect']!r}, which is not another function of the connector")
    if collect["class"] != "read" or "call" not in collect or "async" in collect:
        raise DescriptionError(
            f"{where}: function {name}: async.collect {collect['name']!r} must be a read function with a call, not asynchronous itself"
        )
    to = declared["job_id"]["to"]
    if collect["input"].get("required", []) != [to] or to not in collect["input"]["properties"]:
        raise DescriptionError(
            f"{where}: function {name}: async.job_id.to {to!r} must be the only required argument of {collect['name']!r}"
        )
    timeout = function.get("timeout_s", data["connector"].get("timeout_s", DEFAULT_TIMEOUT_S))
    if "within_s" in declared and declared["within_s"] <= timeout:
        raise DescriptionError(
            f"{where}: function {name}: async.within_s {declared['within_s']} must exceed the timeout of the submission ({timeout} s)"
        )
    if "settle" in function.get("cost", {}) and ("pagination" in collect or "settle" in collect.get("cost", {})):
        raise DescriptionError(
            f"{where}: function {name}: its quantity is read in the responses of {collect['name']!r}, "
            "which must be neither paginated nor settled on its own"
        )


# Les refus de la règle 29, les mêmes des deux côtés (cas communs `connectors/_cases/inline_file.yaml`), dans l'ordre où
# ils se jugent.
INLINE_FILE_REFUSALS = ("inline_file_not_placed", "inline_file_multipart", "inline_file_method", "inline_file_paginated",
                        "inline_file_argument_type", "inline_file_template", "inline_file_first", "inline_file_max_bytes")
# Les marqueurs d'un gabarit : le nom et le type MIME du fichier chez l'hôte, ses octets en base64 standard.
INLINE_FILE_MARKERS = ("{name}", "{type}", "{base64}")
# Le marqueur de l'élément de tête (`first`) : le texte de son argument.
INLINE_FILE_FIRST_MARKER = "{value}"
# Le plafond du total des octets décodés des fichiers d'un argument, pour un appel (25 Mio), et son défaut (4 Mio).
INLINE_FILE_MAX_BYTES = 26_214_400
INLINE_FILE_DEFAULT_MAX_BYTES = 4_194_304
# Un marqueur, connu ou non, n'importe où dans un texte.
_MARKER = re.compile(r"\{[^{}]*\}")


def inline_files(call: dict) -> dict | None:
    """Les fichiers encodés dans le corps d'une requête, défauts résolus (`max_bytes` de 4 Mio), dans l'ordre du fichier :
    la forme que porte la sortie TypeScript, pour que l'hôte n'ait aucun défaut à connaître."""
    declared = call.get("inline_files")
    if declared is None:
        return None
    return {argument: {"item": spec["item"], **{key: spec[key] for key in ("types", "first") if key in spec},
                       "max_bytes": spec.get("max_bytes", INLINE_FILE_DEFAULT_MAX_BYTES)}
            for argument, spec in declared.items()}


def _inline_file_type(schema: dict) -> bool:
    """Un identifiant de fichier (un texte), ou une liste d'identifiants bornée par `maxItems`."""
    if schema.get("type") == "string":
        return True
    items = schema.get("items")
    return (schema.get("type") == "array" and isinstance(items, dict) and items.get("type") == "string"
            and isinstance(schema.get("maxItems"), int))


def _inline_file_template(item: dict, marker: str = "{base64}", markers: tuple[str, ...] = INLINE_FILE_MARKERS) -> bool:
    """Un gabarit qui porte `marker` une fois, chaque texte une constante sans marqueur ou exactement l'un de `markers`."""
    if list(item.values()).count(marker) != 1:
        return False
    return all(not isinstance(value, str) or value in markers or not _MARKER.search(value) for value in item.values())


def _inline_file_first(function: dict, argument: str, first: dict) -> bool:
    """L'élément de tête : un texte requis, devant une liste de fichiers requise, dans un gabarit qui porte ce texte une fois."""
    schema = function["input"]
    properties, required = schema["properties"], schema.get("required", [])
    text = first["argument"]
    return ((properties.get(text) or {}).get("type") == "string" and properties[argument].get("type") == "array"
            and {text, argument} <= set(required)
            and _inline_file_template(first["item"], INLINE_FILE_FIRST_MARKER, (INLINE_FILE_FIRST_MARKER,)))


def inline_file_refusal(function: dict) -> tuple[str, str, str] | None:
    """Le premier défaut d'un fichier encodé dans le corps, `(code, argument, raison)`, ou `None` : la règle 29, hors de
    toute description, que les cas communs rejouent."""
    call = function.get("call") or {}
    declared = call.get("inline_files")
    if not declared:
        return None
    first = next(iter(declared))
    placed = {argument for _, argument in body_entries(call["body"])} if isinstance(call.get("body"), dict) else set()
    placed |= {body_argument(call)} - {None}
    for argument in declared:
        if argument not in placed:
            return ("inline_file_not_placed", argument,
                    "is placed neither in the body map nor as the whole body: a file encoded in JSON goes in the body")
    if "files" in call:
        return ("inline_file_multipart", first, "a multipart body (files) is a form, never a JSON body with a file in it")
    if call["method"] not in FILE_METHODS:
        return ("inline_file_method", first, f"needs a method that sends a body ({', '.join(FILE_METHODS)}), not {call['method']}")
    if "pagination" in function:
        return ("inline_file_paginated", first, "a function that sends files is not paginated: a file is sent once")
    properties = function["input"]["properties"]
    for argument in declared:
        if not _inline_file_type(properties.get(argument) or {}) or argument in (call.get("encode") or {}):
            return ("inline_file_argument_type", argument,
                    "must be the id of a file (type: string) or a bounded list of ids (type: array, items type: string, "
                    "maxItems), never encoded")
    for argument, spec in declared.items():
        if not _inline_file_template(spec["item"]):
            return ("inline_file_template", argument,
                    "item must hold {base64} exactly once, and each text is a constant without a marker or exactly "
                    f"one of {', '.join(INLINE_FILE_MARKERS)}")
    for argument, spec in declared.items():
        if "first" in spec and not _inline_file_first(function, argument, spec["first"]):
            return ("inline_file_first", argument,
                    "first needs a required text argument (type: string) before a required list of files, and an item "
                    f"that holds {INLINE_FILE_FIRST_MARKER} exactly once, each other text a constant without a marker")
    for argument, spec in declared.items():
        if not 1 <= spec.get("max_bytes", INLINE_FILE_DEFAULT_MAX_BYTES) <= INLINE_FILE_MAX_BYTES:
            return ("inline_file_max_bytes", argument, f"max_bytes goes from 1 to {INLINE_FILE_MAX_BYTES} (25 MiB)")
    if sum(spec.get("max_bytes", INLINE_FILE_DEFAULT_MAX_BYTES) for spec in declared.values()) > INLINE_FILE_MAX_BYTES:
        return ("inline_file_max_bytes", first, f"max_bytes of all the arguments totals {INLINE_FILE_MAX_BYTES} (25 MiB) at most")
    return None


def check_inline_files(function: dict, where: str) -> None:
    """Règle 29 : un fichier encodé dans un corps JSON, placé au corps, sans multipart ni pagination, dans une requête
    qui envoie un corps ; un identifiant ou une liste bornée d'identifiants ; un gabarit qui porte ses octets une fois."""
    refusal = inline_file_refusal(function)
    if refusal is not None:
        code, argument, reason = refusal
        raise DescriptionError(f"{where}: function {function['name']}: call.inline_files {argument!r}: {code}: {reason}")


# Les refus de la règle 30, les mêmes des deux côtés (cas communs `connectors/_cases/multipart_related.yaml`), dans
# l'ordre où ils se jugent.
MULTIPART_REFUSALS = ("multipart_without_files", "multipart_related_file_count", "multipart_related_file_optional")


def multipart_refusal(function: dict) -> tuple[str, str] | None:
    """Le premier défaut d'un corps multipart/related, `(code, raison)`, ou `None` : la règle 30, hors de toute
    description, que les cas communs rejouent."""
    call = function.get("call") or {}
    if "multipart" not in call:
        return None
    files = call.get("files") or {}
    if not files:
        return ("multipart_without_files", "says how call.files is sent: without a file part, there is no multipart body")
    if len(files) != 1:
        return ("multipart_related_file_count",
                "a multipart/related body is the JSON metadata, then exactly one file: call.files holds one part")
    (argument,) = files.values()
    if argument not in function["input"].get("required", []):
        return ("multipart_related_file_optional",
                f"the file argument {argument!r} is required: a multipart/related body always has its file")
    return None


def check_multipart(function: dict, where: str) -> None:
    """Règle 30 : un corps multipart/related, les métadonnées en JSON puis exactement un fichier, toujours donné."""
    refusal = multipart_refusal(function)
    if refusal is not None:
        code, reason = refusal
        raise DescriptionError(f"{where}: function {function['name']}: call.multipart: {code}: {reason}")


def check_files(function: dict, where: str) -> None:
    """Règle 14 : les parties fichier d'un corps multipart, dans une requête qui envoie un corps, une fois, sans
    pagination ; l'argument d'une partie porte l'identifiant d'un fichier en transit, un texte."""
    call = function.get("call") or {}
    files = call.get("files")
    if not files:
        return
    name = function["name"]
    if call["method"] not in FILE_METHODS:
        raise DescriptionError(f"{where}: function {name}: call.files needs a method that sends a body ({', '.join(FILE_METHODS)})")
    if "pagination" in function:
        raise DescriptionError(f"{where}: function {name}: a function that sends files is not paginated: a file is sent once")
    texts = set(argument_table(call, "body")) | set((call.get("constants") or {}).get("body") or {})
    for part, argument in files.items():
        if part in texts:
            raise DescriptionError(f"{where}: function {name}: multipart part {part!r} is both a file and a body value")
        if function["input"]["properties"][argument].get("type") != "string":
            raise DescriptionError(
                f"{where}: function {name}: file argument {argument!r} must be type: string, the id of a transit file"
            )


# Les types qu'un navigateur rend en page ou exécute : jamais le type d'un fichier rendu, que l'hôte sert à une personne.
PAGE_OR_SCRIPT_TYPES = frozenset({
    "text/html", "application/xhtml+xml", "image/svg+xml", "text/xml", "application/xml", "text/xsl",
    "text/javascript", "application/javascript", "application/x-javascript", "text/ecmascript",
    "application/ecmascript", "text/jscript", "text/livescript", "text/vbscript", "application/wasm",
})
# Les sorties qu'un fichier exclut : il est toute la sortie de la fonction.
NOT_WITH_FILE = ("items", "strip", "keep", "keep_optional", "projection", "schema")
EXTENSION_AT_END = re.compile(r"\.([a-z0-9]{1,16})$")
# La plus grande borne de cet argument : un nom de fichier a 255 caractères au plus, des deux côtés.
FILE_NAME_MAX_LENGTH = 255


# Le plafond d'un fichier rendu, et son défaut : 50 Mo, celui d'un fichier chez l'hôte d'oto 2 (le `default` du schéma).
DEFAULT_MAX_BYTES = 52_428_800
# Le plafond d'un fichier `from: json` ou `from: text`, et son défaut : 4 Mo, celui d'une réponse JSON chez l'hôte d'oto 2.
JSON_MAX_BYTES = 4_194_304
# Les sources lues dans la réponse JSON entière, ou sa branche au chemin facultatif `path`, bornées comme elle.
JSON_SOURCES = ("json", "text")
# Les refus de la règle 17 qui portent un code, les mêmes des deux côtés (cas communs `connectors/_cases/file.yaml`), dans
# l'ordre où ils se jugent.
FILE_DECLARATION_REFUSALS = ("file_output_not_alone", "file_auth_not_url", "file_origin_not_account",
                             "file_origin_malformed", "file_within_source", "file_json_types", "file_json_name", "file_json_max_bytes", "file_text_types", "file_text_max_bytes",
                             "file_name_prefix_not_constant", "file_name_optional", "file_name_not_text",
                             "file_name_unbounded", "file_name_too_long")
# L'origine d'un téléchargement : `https://`, puis un nom d'hôte exact d'au moins deux segments, en minuscules ASCII. Ni
# port, ni chemin, ni identifiants, ni joker, ni point final ; le dernier segment commence par une lettre : jamais une
# adresse IP, sous aucune écriture. Le même motif que l'hôte.
FILE_ORIGIN = re.compile(r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z](?:[a-z0-9-]{0,61}[a-z0-9])")


def output_file(function: dict) -> dict | None:
    """Le fichier rendu d'une fonction, ses défauts résolus (`auth: none` d'une adresse, `max_bytes` de 50 Mo), ses clés
    dans l'ordre du format : la forme que portent les deux sorties, pour que l'hôte et la lib n'aient aucun défaut à
    connaître."""
    file = (function.get("output") or {}).get("file")
    if file is None:
        return None
    resolved: dict = {"from": file["from"]}
    if "within" in file:
        resolved["within"] = file["within"]
    if "path" in file:
        resolved["path"] = file["path"]
    if file["from"] == "url" or "auth" in file:
        resolved["auth"] = file.get("auth", "none")
    if "origin" in file:
        resolved["origin"] = file["origin"]
    if "types" in file:
        resolved["types"] = file["types"]
    resolved["name"] = {key: file["name"][key] for key in ("header", "path", "template") if key in file["name"]}
    resolved["max_bytes"] = file.get("max_bytes", JSON_MAX_BYTES if file["from"] in JSON_SOURCES else DEFAULT_MAX_BYTES)
    if "fallback_encoding" in file:
        resolved["fallback_encoding"] = file["fallback_encoding"]
    return resolved


def page_or_script(mime: str) -> bool:
    """Un type qu'un navigateur rend en page ou exécute : HTML, SVG, tout XML, JavaScript."""
    return mime in PAGE_OR_SCRIPT_TYPES or mime.endswith("+xml") or mime.endswith("/xml")


def text_type(mime: str) -> bool:
    """Un type de texte, celui d'un fichier `from: text` : `text/*` ou `application/json` (une page ou un script reste
    refusé par la règle 17, comme pour tout fichier)."""
    return mime.startswith("text/") or mime == "application/json"


def output_file_refusal(function: dict) -> tuple[str, str] | None:
    """Le premier refus à code d'un fichier rendu, `(code, raison)`, ou `None` : la part de la règle 17 que les cas
    communs rejouent, hors de toute description."""
    output = function.get("output") or {}
    file = output.get("file")
    if file is None:
        return None
    if any(key in output for key in NOT_WITH_FILE):
        return ("file_output_not_alone", "excludes items, strip, keep, projection and schema: the file is the whole output")
    source = file["from"]
    if "auth" in file and source != "url":
        return ("file_auth_not_url", "auth is only for from: url: nothing else is downloaded")
    if "origin" in file:
        if file.get("auth") != "account":
            return ("file_origin_not_account", "origin is only for auth: account: it names who receives the "
                                               "account's authentication")
        if FILE_ORIGIN.fullmatch(file["origin"]) is None:
            return ("file_origin_malformed", "origin is https:// and one exact host name, lowercase, without port or path")
    if "within" in file and source not in ("base64", "base64url"):
        return ("file_within_source", "within is only for from: base64 or base64url: the encoded bytes of an element of a list")
    if source == "text":
        if not all(text_type(mime) for mimes in file["types"].values() for mime in mimes):
            return ("file_text_types", "every type of a text file is text/* or application/json: its bytes are a string "
                                       "of the JSON answer, written as is")
        if file.get("max_bytes", JSON_MAX_BYTES) > JSON_MAX_BYTES:
            return ("file_text_max_bytes", f"max_bytes is {JSON_MAX_BYTES} at most with from: text, that of a JSON answer")
    if source != "json":
        return file_name_refusal(function)
    if "types" in file:
        return ("file_json_types", "types is refused with from: json, whose type is application/json")
    naming = file["name"]
    if set(naming) != {"template"} or not naming["template"].endswith(".json"):
        return ("file_json_name", "the name of a JSON file is its template alone, which ends with .json")
    if file.get("max_bytes", JSON_MAX_BYTES) > JSON_MAX_BYTES:
        return ("file_json_max_bytes", f"max_bytes is {JSON_MAX_BYTES} at most with from: json, that of a JSON answer")
    return None


def file_name_refusal(function: dict) -> tuple[str, str] | None:
    """Le refus à code de l'argument qui finit le gabarit du nom, `(code, raison)`, ou `None`."""
    if not named_by_argument(function):
        return None
    prefix = function["output"]["file"]["name"]["template"][: -len(FILE_NAME_AT_END)]
    if "{" in prefix or "}" in prefix:
        return ("file_name_prefix_not_constant", f"the name template is {FILE_NAME_AT_END} after a constant prefix, "
                                                 "which cites no argument")
    schema = function["input"]
    if FILE_NAME_ARGUMENT not in schema.get("required", []):
        return ("file_name_optional", f"{FILE_NAME_ARGUMENT}, which ends the name template, is a required argument")
    argument = schema.get("properties", {}).get(FILE_NAME_ARGUMENT, {})
    if argument.get("type") != "string":
        return ("file_name_not_text", f"{FILE_NAME_ARGUMENT}, which ends the name template, is type: string")
    if "maxLength" not in argument:
        return ("file_name_unbounded", f"{FILE_NAME_ARGUMENT}, which ends the name template, has a maxLength")
    if argument["maxLength"] > FILE_NAME_MAX_LENGTH:
        return ("file_name_too_long", f"{FILE_NAME_ARGUMENT}, which ends the name template, has a maxLength of "
                                      f"{FILE_NAME_MAX_LENGTH} at most, that of a file name")
    return None


def check_output_file(data: dict, function: dict, where: str) -> None:
    """Règle 17 : un fichier rendu est toute la sortie d'un seul appel ; ses octets, son nom et ses types se lisent là
    où la réponse les porte, et son nom se fabrique toujours des arguments requis."""
    file = (function.get("output") or {}).get("file")
    if file is None:
        return
    name = function["name"]
    at = f"{where}: function {name}: output.file"
    refusal = output_file_refusal(function)
    if refusal is not None:
        code, reason = refusal
        raise DescriptionError(f"{at}: {code}: {reason}")
    if "pagination" in function:
        raise DescriptionError(f"{where}: function {name}: a function that renders a file is not paginated: one call, one file")
    if "async" in function:
        raise DescriptionError(f"{where}: function {name}: a function that renders a file is not asynchronous")
    submitter = next((f["name"] for f in data["functions"] if (f.get("async") or {}).get("collect") == name), None)
    if submitter is not None:
        raise DescriptionError(
            f"{where}: function {name}: renders a file and collects the asynchronous job of {submitter!r}: a collect answers JSON"
        )
    source = file["from"]
    if source not in ("body", *JSON_SOURCES) and "path" not in file:
        raise DescriptionError(f"{at}.path is required unless from: body, json or text: it points at the address or the "
                               "encoded bytes")
    if source == "body" and "path" in file:
        raise DescriptionError(f"{at}.path is refused with from: body, whose bytes are the whole answer")
    naming = file["name"]
    if "header" in naming and source not in ("body", "url"):
        raise DescriptionError(f"{at}.name.header is only for from: body or url: a base64 field has no headers of its own")
    if "path" in naming and source == "body":
        raise DescriptionError(f"{at}.name.path is refused with from: body, which has no JSON")
    template = naming["template"]
    required = set(function["input"].get("required", []))
    for argument in PATH_PARAM.findall(template):
        if argument not in required:
            raise DescriptionError(f"{at}.name.template cites {argument!r}, which is not a required input argument")
    if source == "json":
        return
    end = EXTENSION_AT_END.search(template)
    if not named_by_argument(function) and (end is None or end.group(1) not in file["types"]):
        declared = ", ".join(f".{extension}" for extension in file["types"])
        raise DescriptionError(f"{at}.name.template must end with a declared extension ({declared}) or with "
                               f"{FILE_NAME_AT_END}")
    problem = fallback_encoding_problem(file)
    if problem is not None:
        raise DescriptionError(f"{at}: {problem}")
    html_text = source == "body" and names_closed_page(data["connector"].get("auth"))
    for extension, mimes in file["types"].items():
        for rank, mime in enumerate(mimes):
            if html_text and extension == "txt" and mime == "text/html" and rank > 0:
                continue
            if page_or_script(mime):
                raise DescriptionError(f"{at}.types: {mime!r} is a type a browser renders as a page or runs")
    if source == "body" and "expect" in function:
        raise DescriptionError(f"{where}: function {name}: expect is refused with output.file from: body, which has no JSON")


# Les refus de la règle 19 : l'exemple de réponse, une garde de la fabrique seulement (l'hôte ne le voit jamais).
SAMPLE_REFUSALS = ("strip_path_absent", "strip_path_unsampled", "strip_sample_foreign_address", "strip_sample_unused")
# Les refus de la règle 32 qui jugent l'exemple de réponse, une garde de la fabrique seulement, dans l'ordre où ils se
# jugent.
KEEP_SAMPLE_REFUSALS = ("keep_path_unsampled", "keep_path_absent", "keep_key_unsampled")
# Une adresse dans un texte : `scheme://autorité`, ou un courriel ; seuls les domaines réservés aux tests y sont admis.
ADDRESS = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://([^\s/?#]*)")
MAIL = re.compile(r"[^\s@/:]+@([A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)")
RESERVED_TLDS = ("test", "example", "invalid", "localhost")
RESERVED_DOMAINS = ("example.com", "example.net", "example.org")


def _reserved(host: str) -> bool:
    host = host.lower().strip("[]").rstrip(".")
    return (host == "localhost" or host.rsplit(".", 1)[-1] in RESERVED_TLDS
            or any(host == domain or host.endswith("." + domain) for domain in RESERVED_DOMAINS))


def _foreign(text: str) -> bool:
    """Un texte qui nomme une adresse hors des domaines réservés, ou des identifiants dans une adresse."""
    for authority in ADDRESS.findall(text):
        if "@" in authority or not _reserved(authority.rsplit(":", 1)[0] if authority.count(":") == 1 else authority):
            return True
    return any(not _reserved(domain) for domain in MAIL.findall(text))


def _texts(value: object, at: str):
    """Chaque texte d'un JSON (clé ou valeur), avec sa place (`call.recording`, `calls.0`)."""
    if isinstance(value, dict):
        for key, inner in value.items():
            place = f"{at}.{key}" if at else str(key)
            yield place, str(key)
            yield from _texts(inner, place)
    elif isinstance(value, list):
        for index, inner in enumerate(value):
            yield from _texts(inner, f"{at}.{index}" if at else str(index))
    elif isinstance(value, str):
        yield at or "(root)", value


def _value_at(value: object, path: str) -> object:
    """La valeur au chemin pointé de `items`, un index de liste en nombre (la lecture de l'exécution)."""
    for key in path.split("."):
        if isinstance(value, list) and key.isdigit():
            value = value[int(key)] if int(key) < len(value) else None
        elif isinstance(value, dict):
            value = value.get(key)
        else:
            return None
    return value


def _designates(value: object, keys: list[str]) -> bool:
    """Le chemin atteint sa clé dans au moins un élément : une liste se traverse, comme à l'exécution."""
    if isinstance(value, list):
        return any(_designates(element, keys) for element in value)
    if not isinstance(value, dict) or keys[0] not in value:
        return False
    return len(keys) == 1 or _designates(value[keys[0]], keys[1:])


def _reached(value: object, keys: list[str]) -> list:
    """Les valeurs au bout du chemin, une liste traversée en chemin comme à la place, comme à l'exécution ; une valeur
    absente, ou nulle, scalaire en chemin, ne mène nulle part."""
    if isinstance(value, list):
        return [found for element in value for found in _reached(element, keys)]
    if not keys:
        return [value]
    if not isinstance(value, dict) or keys[0] not in value:
        return []
    return _reached(value[keys[0]], keys[1:])


def _keep_sample_refusal(root: object, keep: dict[str, list[str]], where: str) -> tuple[str, str, str] | None:
    """La part de la règle 32 qui juge l'exemple : chaque chemin de `keep` y désigne au moins un objet, et rien d'autre
    qu'un objet ou `null` ; chaque clé gardée apparaît dans au moins un objet désigné."""
    for path, kept in keep.items():
        reached = [value for value in _reached(root, path.split(".")) if value is not None]
        if any(not isinstance(value, dict) for value in reached):
            return ("keep_path_absent", path, f"designates in {where} a value that is neither an object nor a list of objects")
        if not reached:
            return ("keep_path_absent", path, f"designates no object in {where}")
        sampled = {key for value in reached for key in value}
        missing = next((key for key in kept if key not in sampled), None)
        if missing is not None:
            return ("keep_key_unsampled", path, f"the kept key {missing!r} is in no object it designates in {where}")
    return None


def sample_refusal(output: dict) -> tuple[str, str | None, str] | None:
    """Le premier défaut de l'exemple de réponse, `(code, chemin ou None, raison)`, ou `None` : la règle 19, puis la part
    de la règle 32 qui juge l'exemple."""
    strip = output.get("strip") or []
    keep = output.get("keep") or {}
    dotted = [path for path in strip if "." in path]
    if "sample" not in output:
        if dotted:
            return ("strip_path_unsampled", dotted[0],
                    "a dotted path needs output.sample, a made-up raw answer it is judged against")
        if keep:
            return ("keep_path_unsampled", next(iter(keep)),
                    "keep needs output.sample, a made-up raw answer it is judged against")
        return None
    if not dotted and not keep:
        return ("strip_sample_unused", None,
                "a sample serves only to judge the dotted paths of strip and the paths of keep, and none is declared")
    sample = output["sample"]
    for place, text in _texts(sample, ""):
        if _foreign(text):
            return ("strip_sample_foreign_address", None,
                    f"the text at {place!r} names an address outside the domains reserved for tests (.test, .example, "
                    ".invalid, localhost, example.com) or credentials in an address: a sample holds made-up values only")
    root = sample
    if "items" in output:
        root = _value_at(sample, output["items"])
        if not isinstance(root, list):
            reason = f"output.items {output['items']!r} is not a list in output.sample"
            return ("strip_path_absent", strip[0], reason) if strip else ("keep_path_absent", next(iter(keep)), reason)
    where = "each element of items" if "items" in output else "output.sample"
    for path in strip:
        if not _designates(root, path.split(".")):
            return ("strip_path_absent", path, f"designates nothing in {where}")
    return _keep_sample_refusal(root, keep, where)


def output_refusal(output: dict) -> tuple[str, str | None, str] | None:
    """Le premier défaut de `strip`, de `keep` et de leur exemple : la règle 18, la forme de `keep` (règle 32), puis
    l'exemple (règle 19 et la part de la règle 32 qui le juge)."""
    return ((strip_refusal(output["strip"]) if output.get("strip") else None)
            or (keep_refusal(output.get("keep") or {}, output.get("strip"), output.get("keep_optional"),
                             output.get("projection"))
                if output.get("keep") or output.get("keep_optional") else None)
            or sample_refusal(output))


def output_refusal_at(code: str, path: str | None) -> str:
    """La place que nomme un refus de `output_refusal` : l'exemple, un chemin de `keep` ou un chemin de `strip`."""
    if path is None:
        return "output.sample"
    return f"output.keep {path!r}" if code.startswith("keep_") else f"output.strip {path!r}"


def check_output_paths(function: dict, where: str) -> None:
    """Règles 18, 19 et 32 : chaque chemin de `strip` est bien formé, déclaré une fois, sous aucun autre, chaque chemin
    de `keep` bien formé, sous aucun autre ni sous un chemin de `strip`, ses clés bien formées, et l'exemple de réponse,
    qui n'est là que pour eux, porte ce que désignent un chemin à points de `strip` et chaque chemin de `keep`."""
    refusal = output_refusal(function.get("output") or {})
    if refusal is not None:
        code, path, reason = refusal
        raise DescriptionError(f"{where}: function {function['name']}: {output_refusal_at(code, path)}: {code}: {reason}")


def _check_template(
    template: str, at: str, settings: dict[str, dict], from_token: set[str], where: str, identity: str | None = None,
) -> set[str]:
    """Un gabarit d'adresse : chaque `{nom}` est un réglage déclaré (ou une valeur du jeton, ou l'identité du compte
    quand `identity` la nomme), à sa place."""
    cited = PATH_PARAM.findall(template)
    for position, name in enumerate(cited):
        head = position == 0 and template.startswith("{")
        if name in from_token:
            continue
        if name == identity:
            _check_identity_place(template, at, name, where)
            continue
        setting = settings.get(name)
        if setting is None:
            known = sorted(settings) + sorted(from_token)
            raise DescriptionError(
                f"{where}: {at} cites {{{name}}}, which is not a declared setting ({', '.join(known) or 'none declared'})"
            )
        if head and setting["type"] != "url":
            raise DescriptionError(f"{where}: {at} starts with {{{name}}}, which is not a url setting")
        if not head and setting["type"] == "url":
            raise DescriptionError(f"{where}: {at} cites the url setting {{{name}}} elsewhere than at its head")
    return set(cited)


def _check_identity_place(url: str, at: str, identity: str, where: str) -> None:
    if not AFTER_HOST.match(url[: url.index("{" + identity + "}")]):
        raise DescriptionError(f"{where}: {at} cites the account identity {{{identity}}} elsewhere than after the host")


def _check_urls_by_setting(urls: dict, at: str, settings: dict[str, dict], where: str, identity: str | None = None) -> set[str]:
    for url in urls["values"].values():
        for name in PATH_PARAM.findall(url):
            if name != identity:
                raise DescriptionError(f"{where}: {at}.values cites {{{name}}}, which is not the account identity")
            _check_identity_place(url, f"{at}.values", name, where)
    setting = settings.get(urls["setting"])
    if setting is None or setting["type"] != "choice":
        raise DescriptionError(f"{where}: {at}.setting names {urls['setting']!r}, which is not a choice setting")
    if set(urls["values"]) != set(setting["choices"]):
        raise DescriptionError(
            f"{where}: {at}.values must give a URL to each choice of {urls['setting']!r} "
            f"({', '.join(setting['choices'])}), and to nothing else"
        )
    return {urls["setting"]}


def _check_header_template(value: str, at: str, settings: dict[str, dict], where: str) -> set[str]:
    """Un en-tête du connecteur : chaque `{nom}` est un réglage `choice` ou `text` déclaré ; un réglage `url` n'y entre
    jamais (une adresse n'est pas la valeur d'un en-tête)."""
    if PATH_PARAM.sub("", value).count("{") or PATH_PARAM.sub("", value).count("}"):
        raise DescriptionError(f"{where}: {at} has a brace outside a {{setting}} citation")
    cited = PATH_PARAM.findall(value)
    for name in cited:
        setting = settings.get(name)
        if setting is None:
            raise DescriptionError(
                f"{where}: {at} cites {{{name}}}, which is not a declared setting ({', '.join(sorted(settings)) or 'none declared'})"
            )
        if setting["type"] == "url":
            raise DescriptionError(f"{where}: {at} cites the url setting {{{name}}}: a header cites a choice or text setting")
    return set(cited)


def check_settings(connector: dict, functions: list[dict], where: str) -> None:
    """Règle 6 : réglages déclarés une fois, cités à leur place, tous cités."""
    auth = connector["auth"]
    settings = {s["name"]: s for s in connector.get("settings", [])}
    from_token = set(auth.get("from_token", []))
    names = [f["name"] for f in connector.get("credential", [])] + [s["name"] for s in connector.get("settings", [])]
    names += list(from_token)
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise DescriptionError(f"{where}: name(s) declared twice among credential, settings and from_token: {', '.join(twice)}")
    for setting in settings.values():
        if "default" in setting and setting["default"] not in setting["choices"]:
            raise DescriptionError(f"{where}: setting {setting['name']!r}: default {setting['default']!r} is not one of its choices")
    identity = (connector.get("account_identity") or {}).get("name")
    cited: set[str] = set()
    if "base_url" in connector:
        cited |= _check_template(connector["base_url"], "base_url", settings, from_token, where, identity)
    if "base_urls" in connector:
        cited |= _check_urls_by_setting(connector["base_urls"], "base_urls", settings, where, identity)
    for key in ("token_url", "authorize_url"):
        if key in auth:
            cited |= _check_template(auth[key], f"auth.{key}", settings, set(), where)
    for key in ("identity", "revoke"):
        if "url" in auth.get(key, {}):
            cited |= _check_template(auth[key]["url"], f"auth.{key}.url", settings, set(), where)
    for at, urls in auth_urls_by_setting(auth).items():
        cited |= _check_urls_by_setting(urls, f"auth.{at}", settings, where)
    for header, value in (connector.get("headers") or {}).items():
        cited |= _check_header_template(value, f"headers.{header}", settings, where)
    for function in functions:
        cited |= set(query_settings(function).values())
    unused = sorted(set(settings) - cited)
    if unused:
        raise DescriptionError(f"{where}: setting(s) {', '.join(unused)} cited by no URL, connector header nor call.query_settings")


def check_account_identity(data: dict, where: str) -> None:
    """Règle 8 : l'identité d'un compte rattaché a un nom à elle, n'est citée que par l'adresse de base, après l'hôte, et
    jamais fournie par l'agent. La place dans le gabarit se vérifie avec les réglages (règle 6)."""
    connector = data["connector"]
    declared = connector.get("account_identity")
    if declared is None:
        return
    identity = declared["name"]
    for kind, names in (
        ("a credential field", [f["name"] for f in connector.get("credential", [])]),
        ("a setting", [s["name"] for s in connector.get("settings", [])]),
        ("a value of auth.from_token", connector["auth"].get("from_token", [])),
    ):
        if identity in names:
            raise DescriptionError(f"{where}: account_identity {identity!r} is also the name of {kind}")
    if "base_url" in connector:
        urls = [("base_url", connector["base_url"])]
    else:
        urls = [(f"base_urls.values.{k}", v) for k, v in (connector.get("base_urls") or {}).get("values", {}).items()]
    if not urls:
        raise DescriptionError(f"{where}: account_identity {identity!r} needs a base_url that cites it")
    for at, url in urls:
        if "{" + identity + "}" not in url:
            raise DescriptionError(f"{where}: {at} does not cite the account identity {{{identity}}}")
    auth = connector["auth"]
    others = [(f"auth.{key}", auth[key]) for key in ("token_url", "authorize_url") if key in auth]
    others += [(f"auth.token_urls.values.{k}", v) for k, v in (auth.get("token_urls") or {}).get("values", {}).items()]
    for at, url in others:
        if identity in PATH_PARAM.findall(url):
            raise DescriptionError(f"{where}: {at} cites the account identity {{{identity}}}, which only the base URL cites")
    if identity.lower() in {header.lower() for header in connector.get("headers") or {}}:
        raise DescriptionError(f"{where}: the connector header {identity!r} bears the name of the account identity")
    for function in data["functions"]:
        name = function["name"]
        if identity in function["input"]["properties"]:
            raise DescriptionError(
                f"{where}: function {name}: input argument {identity!r} bears the name of the account identity, "
                "which only the base URL cites"
            )
        call = function.get("call")
        if call is None:
            continue
        if identity in PATH_PARAM.findall(call["path"]):
            raise DescriptionError(f"{where}: function {name}: the path cites the account identity {{{identity}}}")
        for kind in PLACES:
            mapping = argument_table(call, kind)
            if kind == "body":
                # Toute clé d'un chemin emboîté, à chaque profondeur.
                api_names = {key for path, _ in body_entries(call["body"] if isinstance(call.get("body"), dict) else {})
                             for key in path}
            else:
                api_names = {n.lower() for n in mapping} if kind == "headers" else set(mapping)
            if identity in api_names or identity in mapping.values():
                raise DescriptionError(
                    f"{where}: function {name}: {kind} parameter {identity!r} bears the name of the account identity"
                )
        if identity in query_settings(function):
            raise DescriptionError(
                f"{where}: function {name}: call.query_settings {identity!r} bears the name of the account identity"
            )
        for kind, constants in (call.get("constants") or {}).items():
            if identity in ({n.lower() for n in constants} if kind == "headers" else set(constants)):
                raise DescriptionError(
                    f"{where}: function {name}: constant {kind} {identity!r} bears the name of the account identity"
                )


def check_accounts_never_shared(connector: dict, where: str) -> None:
    """Règle 35, sur un accès : la marque ne va qu'avec un accès que chaque personne ouvre pour elle-même. Un compte
    d'organisation ou d'équipe (`byo_org`), ou aucune personne qui l'ouvre, la contredit."""
    if "accounts_never_shared" not in connector:
        return
    modes = connector.get("modes", [])
    if "byo_org" in modes:
        raise DescriptionError(f"{where}: accounts_never_shared does not go with the mode byo_org: an account is "
                               "always one person's own")
    kind = connector["auth"]["kind"]
    consent = kind == "oauth2_user" or "account_identity" in connector
    if kind == "none" or not ("byo_user" in modes or ("platform" in modes and consent)):
        raise DescriptionError(f"{where}: accounts_never_shared needs an access each person opens for themselves: "
                               "byo_user, oauth2_user or account_identity")


def covered(scopes: list[str], implies: dict[str, list[str]]) -> set[str]:
    """Les droits que couvrent ceux d'un niveau : eux-mêmes et ce qu'ils impliquent (`scope_implies`, clos)."""
    return set(scopes).union(*(implies.get(scope, []) for scope in scopes))


def served(function: dict, scopes: list[str], implies: dict[str, list[str]]) -> bool:
    """Une fonction (ou une identité lue à une adresse) est servie à un niveau quand chacun des droits qu'elle exige
    est couvert par ceux du niveau."""
    return set(function["scopes"]) <= covered(scopes, implies)


def check_access_levels(data: dict, where: str) -> None:
    """Règle 7 : implication close et utile, `full` couvre tout, identité et sonde servies à chaque niveau, niveau par
    défaut déclaré."""
    auth = data["connector"]["auth"]
    levels = auth.get("access_levels")
    if levels is None:
        return
    implies = auth.get("scope_implies", {})
    granted = {scope for level in levels.values() for scope in level["scopes"]}
    for scope, implied in implies.items():
        if scope not in granted:
            raise DescriptionError(f"{where}: auth.scope_implies: {scope!r} is the scope of no access level")
        missing = sorted({deeper for scope2 in implied for deeper in implies.get(scope2, [])} - set(implied) - {scope})
        if missing:
            raise DescriptionError(
                f"{where}: auth.scope_implies: {scope!r} implies a scope that implies {', '.join(missing)}, "
                f"which {scope!r} must then list too"
            )
    default = auth.get("default_level")
    if default is not None and default not in levels:
        raise DescriptionError(f"{where}: auth.default_level {default!r} is not a declared access level")
    full = covered(levels["full"]["scopes"], implies)
    for name, level in levels.items():
        beyond = sorted(set(level["scopes"]) - full)
        if beyond:
            raise DescriptionError(
                f"{where}: access level {name!r} asks for {', '.join(beyond)}, which level 'full' does not cover"
            )
    for function in data["functions"]:
        beyond = sorted(set(function["scopes"]) - full)
        if beyond:
            raise DescriptionError(
                f"{where}: function {function['name']}: scope(s) {', '.join(beyond)} not covered by level 'full'"
            )
    # Un compte de service (`oauth2_jwt_bearer`) n'a pas d'identité de consentement : seule la sonde est jugée.
    identity = auth.get("identity")
    roles = []
    if identity is not None and "function" in identity:
        roles.append(("auth.identity", identity["function"], next(f for f in data["functions"] if f["name"] == identity["function"])))
    elif identity is not None and "introspect" not in identity:
        roles.append(("auth.identity", identity.get("url", "urls"), identity))
    if "probe" in data["connector"]:
        name = data["connector"]["probe"]["function"]
        roles.append(("probe", name, next(f for f in data["functions"] if f["name"] == name)))
    for role, name, required in roles:
        for level_name, level in levels.items():
            if not served(required, level["scopes"], implies):
                raise DescriptionError(
                    f"{where}: {role} {name!r} is not served at access level {level_name!r}: "
                    f"its scopes ({', '.join(required['scopes'])}) are not all covered"
                )


def check(data: dict, path: pathlib.Path) -> Description:
    where = _relative(path)
    if not isinstance(data, dict):
        raise DescriptionError(f"{where}: not a mapping")
    if isinstance(data.get("connector"), dict):
        check_terms(data["connector"], load_pending(path.parent.parent), where)
    check_schema(data, where)
    if data["connector"]["name"] != path.parent.name:
        raise DescriptionError(f"{where}: connector.name {data['connector']['name']!r} is not the folder name")
    check_prefix(data["connector"], where)
    check_host_forms(data, where)
    check_reserved_code(data, where)
    check_refusal_texts(data, where)
    check_rules(data, where)
    try:
        logo = logo_of(path.parent)
    except LogoError as refused:
        raise DescriptionError(f"{where}: {refused}") from refused
    return Description(path=path, data=data, logo=logo)


def check_prefix(connector: dict, where: str) -> None:
    """Règle 24 : le préfixe des définitions Custom API n'est le nom ni l'espace d'aucun connecteur partagé."""
    for key in ("name", "namespace"):
        if connector[key].startswith(CUSTOM_API_PREFIX):
            raise DescriptionError(
                f"{where}: connector.{key} {connector[key]!r}: the prefix {CUSTOM_API_PREFIX!r} is reserved to the "
                "Custom API definitions of an organisation"
            )


def check_host_forms(data: dict, where: str) -> None:
    """Règle 26 : `auth.kind: host_delegated` et `confirm.by: host` n'appartiennent qu'au profil hôte, jamais à un
    connecteur partagé."""
    connector = data["connector"]
    for auth in [connector.get("auth"), *(access["auth"] for access in connector.get("accesses", []))]:
        if auth is not None and auth["kind"] == "host_delegated":
            raise DescriptionError(
                f"{where}: auth.kind host_delegated belongs to the definition of a host's API (host profile), "
                "never to a shared connector"
            )
    for function in data["functions"]:
        if (function.get("confirm") or {}).get("by") == "host":
            raise DescriptionError(
                f"{where}: function {function['name']}: confirm.by host belongs to the definition of a host's API "
                "(host profile), never to a shared connector"
            )


# Le refus « connexion requise » de la plateforme (docs/conception/refus-de-connexion.md) : aucun refus d'un connecteur
# ne porte son code, que l'hôte servirait sinon pour deux causes.
PLATFORM_CODE = "not_enabled"


def check_reserved_code(data: dict, where: str) -> None:
    """Règle 27 : `not_enabled` est le refus « connexion requise » de la plateforme, jamais un refus d'un connecteur."""
    if any(entry["code"] == PLATFORM_CODE for entry in data["connector"]["errors"]):
        raise DescriptionError(
            f"{where}: connector.errors: the code {PLATFORM_CODE!r} is reserved to the platform's connection refusal; "
            "name a refusal of the service upstream_<cause>"
        )
    for function in data["functions"]:
        if any(refusal["code"] == PLATFORM_CODE for refusal in function.get("refusals", [])):
            raise DescriptionError(
                f"{where}: function {function['name']}: refusals: the code {PLATFORM_CODE!r} is reserved to the "
                "platform's connection refusal; name a refusal of the service upstream_<cause>"
            )


def access_views(data: dict, where: str) -> list[tuple[dict, str]]:
    """Règle 25 : la description telle que la voit chacun de ses accès, avec où le dire ; elle-même pour un connecteur
    qui ne déclare qu'un accès. Deux accès du même nom, deux accès d'origine, ou un accès
    d'origine sans clé saisie (le consentement d'une personne) sont refusés."""
    connector = data["connector"]
    declared = connector.get("accesses")
    if declared is None:
        return [(data, where)]
    names = [access["name"] for access in declared]
    twice = sorted({name for name in names if names.count(name) > 1})
    if twice:
        raise DescriptionError(f"{where}: access name(s) declared twice: {', '.join(twice)}")
    original = [access["name"] for access in declared if "original" in access]
    if len(original) > 1:
        raise DescriptionError(f"{where}: accesses {', '.join(original)} are all original: one at most, the one the connector had first")
    keyless = [access["name"] for access in declared if "original" in access and "credential" not in access]
    if keyless:
        raise DescriptionError(f"{where}: access {keyless[0]} cannot be original: only an access by a typed key can")
    return [({**data, "connector": merged(connector, access)}, f"{where}: access {access['name']}") for access in declared]


def check_rules(data: dict, where: str) -> None:
    """Les règles hors schéma, sur une description déjà validée par le schéma (`check`, et les cas du coût)."""
    views = access_views(data, where)
    for view, at in views:
        check_auth(view["connector"], at)
        check_session_login(view, at)
        check_account_identity(view, at)
        check_accounts_never_shared(view["connector"], at)
        check_settings(view["connector"], data["functions"], at)
        check_login_address(view["connector"], at, view["functions"])
        check_setting_read(view["connector"], at)
    for function in data["functions"]:
        check_free_read(data["connector"], function, where)
        check_arguments(function, where)
        for view, at in views:
            check_constants(view["connector"], function, at)
            check_query_settings(view["connector"], function, at)
        check_checks(function, where)
        check_act(function, where)
        check_timeout(data["connector"], function, where)
        check_background(data, function, where)
        check_cost(function, where)
        check_async(data, function, where)
        check_files(function, where)
        check_inline_files(function, where)
        check_multipart(function, where)
        check_message(function, where)
        check_forward(data, function, where)
        check_output_file(data, function, where)
        check_output_paths(function, where)
        check_personal(function, where)
        check_confirm_reads(data, function, where)
    check_sends(data, where)
    names = [function["name"] for function in data["functions"]]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        raise DescriptionError(f"{where}: function name(s) declared twice: {', '.join(twice)}")
    for view, at in views:
        check_probe(view, at)
        check_access_levels(view, at)
        check_consent_forms(view["connector"], at)
    check_signals(data, where)


def load(path: pathlib.Path) -> Description:
    return check(yaml.safe_load(path.read_text(encoding="utf-8")), path)


def load_all(root: pathlib.Path = CONNECTORS) -> list[Description]:
    descriptions = [load(path) for path in sorted(root.glob("*/connector.yaml"))]
    check_pending(load_pending(root), {description.name for description in descriptions})
    return descriptions
