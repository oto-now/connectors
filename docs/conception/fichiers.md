# Fichiers envoyés et rendus

- **Statut** : validé par le mainteneur le 29/09/2026 (issu du [format de description](format-de-description.md)) ; les sections « Un corps multipart/related », « Un fichier dans un corps JSON » et « Un nom recopié par l'agent » : validées par le mainteneur le 03/12/2026
- **Dernière révision** : 2026-12-28

## Résumé

Un fichier ne passe jamais par le contexte de l'agent, ni en octets ni en adresse. Une fonction qui envoie un fichier à un tiers reçoit l'identifiant d'un fichier de l'hôte (`call.files`, corps `multipart/form-data`, ou `multipart/related` sous `call.multipart` ; `call.inline_files`, le fichier en base64 dans un corps JSON ; `call.message`, la pièce jointe d'un courriel que l'hôte compose, [corps d'une requête](corps-de-requete.md)) ; une fonction dont la sortie est un fichier le déclare par `output.file`, et l'hôte d'oto 2 le range en fichier en transit de la personne qui appelle et ne rend que son identifiant, que l'agent passe tel quel à une fonction qui prend un fichier. Exemple directeur : l'enregistrement d'un appel, que relit une transcription.

## Contexte

- Une adresse signée de tiers fait des centaines de caractères, l'agent l'abîme en la recopiant, elle expire et donne le fichier à qui la détient ; des octets en base64 rempliraient le contexte.
- L'hôte d'oto 2 tient des fichiers en transit, propres à une personne, pour 24 heures, et des fichiers joints à une page (oto-pkg : docs/conception/fichiers-et-stockage.md, « Fichier en transit » ; connecteurs-et-comptes.md, « Fichiers envoyés à un tiers », « Fichiers rendus par un tiers »).

## Objectifs et non-objectifs

- Un argument fichier et une sortie fichier dits dans le fichier de description, exécutés pareil par les deux langages.
- L'entrée reste un JSON Schema 2020-12 standard.
- Hors objectif : la durée et le stockage d'un fichier, règles de l'hôte.

## Conception

### Un fichier envoyé

`call.files` associe un nom de partie à l'argument qui porte l'identifiant d'un fichier, et fait partir le corps en `multipart/form-data` :

```yaml
input:
  type: object
  additionalProperties: false
  required: [company_id, parent_folder_id, file]
  properties:
    company_id: { type: integer }
    parent_folder_id: { type: integer }
    file: { type: string, format: uuid, description: "Id of a transit file of yours: the file to upload." }
    name: { type: string, maxLength: 255 }
call:
  method: POST
  path: "/companies/{company_id}/dms/files"
  body: { parent_folder_id: parent_folder_id, name: name }
  files: { file: file }
```

- Chaque entrée de `body` et chaque constante de corps devient une partie texte (un texte tel quel, un nombre ou un booléen écrit, le reste en JSON) ; chaque entrée de `files`, une partie fichier, au nom et au type du fichier, que l'agent ne fournit pas. Un argument absent ne part pas.
- L'hôte lit le fichier sous l'identité de l'appelant : un fichier en transit de l'appelant, ou un fichier joint à une page qu'il lit, son lien `/f/<id>`. Un identifiant inconnu, échu, d'une autre personne ou d'une page qu'il ne lit pas est refusé de la même façon qu'un fichier inconnu, sans dire pourquoi. Le contenu n'est jamais rendu à l'agent ni écrit au journal.
- Un fichier joint à une page n'est jamais consommé : il vit avec sa page. Après un envoi réussi, l'hôte consomme le fichier en transit (il l'efface) ; sur un refus du tiers ou un envoi ambigu (délai dépassé, 5xx), il ne le consomme pas, et le fichier reste à son auteur jusqu'à son échéance. Le texte servi d'un argument fichier dit les deux sortes : « Id of an audio file: a transit file of yours, or a file on a page you can read (from its link /f/<id>). », et celui de la fonction, quand il dit la consommation, dit qu'un fichier en transit est consommé une fois que le tiers l'accepte et qu'un fichier de page reste.
- La fabrique refuse (règle 14, [fabrique](fabrique.md)) : `files` sur une méthode qui n'envoie pas de corps (`GET`, `DELETE`) ou sur une fonction paginée ; un argument fichier qui n'est pas un texte ou que `encode` nomme ; un nom de partie fichier qui est aussi une entrée ou une constante de `body`. Le corps multipart n'a pas de table emboîtée ni de corps entier ([corps d'une requête](corps-de-requete.md)).
- Le type « fichier » est porté par la place de l'argument, `files`, pas par son schéma.

**Compatibilité des épingles.** Une description qui déclare `call.files` exige oto-core à partir de son commit 3fe2fa6 (fichiers envoyés en multipart, lus sous l'identité de l'appelant) ; une description qui dit un fichier joint à une page l'exige à partir de son commit 9e58c01 : un paquet plus ancien refuse ce fichier comme un fichier inconnu. Un hôte monte ensemble ses deux épingles, celle de ce dépôt et celle d'oto-core. Ce dépôt n'a pas de journal des versions : ce rappel en tient lieu.

### Un corps multipart/related

*Validé par le mainteneur le 03/12/2026 (issue #333).* Certains tiers prennent un fichier et ses métadonnées en un seul `multipart/related` : le JSON des métadonnées, puis le fichier. Le dépôt dans Drive (`POST /upload/drive/v3/files?uploadType=multipart`) en est l'exemple directeur :

```yaml
input:
  type: object
  additionalProperties: false
  required: [file, name]
  properties:
    file: { type: string, format: uuid, description: "Id of the file to upload, 5 MB at most: a transit file of yours, or a file on a page you can read (from its link /f/<id>)." }
    name: { type: string, minLength: 1, maxLength: 255 }
    parent_ids: { type: array, minItems: 1, maxItems: 1, items: { type: string } }
    mime_type: { type: string }
call:
  method: POST
  path: /upload/drive/v3/files
  body: { name: name, parents: parent_ids, mimeType: mime_type }
  files: { media: file }
  multipart: related
  constants:
    query: { uploadType: multipart, supportsAllDrives: true, fields: "id,name,mimeType,parents,webViewLink" }
```

Le corps envoyé, de type `multipart/related; boundary=b; type="application/json"`, chaque ligne finie par CRLF :

```
--b
Content-Type: application/json; charset=UTF-8

{"name":"Contrat signé.pdf","parents":["1AbCdEfGhIjKlMnOpQrStUvWxYz012345"]}
--b
Content-Type: application/pdf

<les octets du fichier>
--b--
```

- `call.multipart: related` change la façon d'envoyer le corps de `call.files`, rien d'autre ; absent, le corps part en `multipart/form-data`. Le corps a le type `multipart/related; boundary=<b>; type="application/json"` : la RFC 2387 (§ 3.1) exige `type`, le type de la première partie, que Drive accepte. Ses parties n'ont pas de nom : le nom de partie de `files` n'est pas envoyé.
- La frontière `b`, l'hôte la tire au hasard à chaque appel : 128 bits au moins, écrits en lettres, chiffres, `-` et `_` (aucun caractère à citer dans l'en-tête), 70 caractères au plus (RFC 2046, § 5.1.1). Il la tire de nouveau si elle paraît dans le contenu, métadonnées ou octets du fichier. Les cas communs injectent la leur, pour un corps attendu exact.
- La première partie est la table `body` et ses constantes, en JSON (`application/json; charset=UTF-8`), écrit comme l'écrit `JSON.stringify` : les constantes du corps d'abord, puis chaque argument donné dans l'ordre de la table, sans espace, les caractères UTF-8 tels quels ; un argument absent ne part pas, `{}` quand rien n'est donné. Les valeurs gardent leur type JSON (un booléen reste un booléen), au contraire des parties texte d'un `multipart/form-data`. La table reste plate et le corps entier refusé, comme pour tout `files` (règles 22 et 20).
- La seconde partie est le fichier, à son type MIME chez l'hôte, ses octets tels quels. Le nom du fichier chez l'hôte n'est pas envoyé : le tiers le prend des métadonnées.
- La sémantique est celle de `call.files` : lu sous l'identité de l'appelant, un fichier en transit à lui ou un fichier joint à une page qu'il lit ; un identifiant inconnu refusé comme inconnu (`not_found`), rien n'étant envoyé ; un fichier en transit consommé après un envoi réussi seulement, jamais un fichier de page ; aucune pagination ; une méthode qui envoie un corps, jamais `GET` (règle 14).
- La fabrique refuse (règle 30, [fabrique](fabrique.md)), dans cet ordre : `multipart` sans `call.files` (`multipart_without_files`) ; plus d'un fichier (`multipart_related_file_count`) ; un argument fichier facultatif (`multipart_related_file_optional`) : le corps a toujours ses deux parties.
- La taille n'a pas de borne propre : le tiers garde la sienne et refuse au-delà (5 Mo pour l'`uploadType=multipart` de Drive, que le texte servi de la fonction dit). Le téléversement en plusieurs requêtes (`uploadType=resumable`) n'est pas écrit.
- Les cas communs (`connectors/_cases/multipart_related.yaml`, sortis en `ts/src/multipart-related-cases.ts`) disent, sur des appels simulés avec un faux magasin de fichiers et une frontière injectée, la requête envoyée et son corps exact, les fichiers consommés, le refus d'un appel (`not_found`) et une fonction refusée par code de la règle 30.

**Compatibilité des épingles.** Un oto-core actuel ne connaît pas `request.multipart` : il l'ignore et envoie le corps en `multipart/form-data`, que le tiers refuse (Drive : un 400). Qu'une clé inconnue de `request` soit refusée à la déclaration est oto-now/oto-core#266, « Connecteurs : refuser à la déclaration une clé inconnue de request » ; l'exécution de `multipart` est oto-now/oto-core#265. Une description qui le déclare n'est épinglée qu'avec un oto-core qui l'exécute, l'épingle de ce dépôt et celle d'oto-core montant ensemble.

### Un fichier dans un corps JSON

*Validé par le mainteneur le 03/12/2026 (issue #327).* Certains tiers prennent une pièce jointe en base64 dans un corps JSON, et non en multipart. `call.inline_files` associe un argument à la façon d'encoder ses fichiers. L'argument est placé au corps comme tout argument, dans la table `body`, plate ou emboîtée ([corps d'une requête](corps-de-requete.md), « Le corps emboîté »), ou en corps entier (`call.body: <argument>`) ; `inline_files` ne change que sa valeur : chaque identifiant de fichier devient l'objet que bâtit le gabarit `item`. Le courriel de Brevo (`POST /smtp/email`), qui prend ses pièces jointes en liste :

```yaml
input:
  properties:
    attachments:
      type: array
      maxItems: 10
      items: { type: string }
      description: "Ids of files to attach: transit files of yours, or files on a page you can read (from its link /f/<id>)."
call:
  method: POST
  path: /smtp/email
  body: { to: to, subject: subject, htmlContent: html, attachment: attachments }
  inline_files:
    attachments:
      item: { name: "{name}", content: "{base64}" }
      max_bytes: 10485760
```

La pièce jointe d'un message de Microsoft Graph, ajoutée à un brouillon : le fichier forme le corps entier.

```yaml
input:
  type: object
  additionalProperties: false
  required: [message_id, file]
  properties:
    message_id: { type: string }
    file: { type: string, description: "Id of a file to attach: a transit file of yours, or a file on a page you can read (from its link /f/<id>)." }
call:
  method: POST
  path: "/me/messages/{message_id}/attachments"
  body: file
  inline_files:
    file:
      item: { "@odata.type": "#microsoft.graph.fileAttachment", name: "{name}", contentType: "{type}", contentBytes: "{base64}" }
      max_bytes: 3145728
```

- Le gabarit `item` est un objet non vide, sous les clés du tiers, qui peuvent commencer par `@` (`@odata.type`). Chaque valeur est une constante (un texte, un nombre ou un booléen) ou exactement l'un des trois marqueurs : `"{name}"` et `"{type}"`, le nom et le type MIME du fichier chez l'hôte, que l'agent ne fournit pas, et `"{base64}"`, ses octets en base64 standard (RFC 4648, § 4), avec remplissage et sans saut de ligne. `{base64}` y figure exactement une fois. Un marqueur est une valeur entière : il ne s'insère pas dans un texte plus long.
- L'argument est un identifiant (`type: string`), qui devient un objet, ou une liste d'identifiants (`type: array`, `items: { type: string }`, `maxItems` exigé), qui devient une liste d'objets, dans l'ordre donné.
- `types`, facultatif, dit les types MIME que le tiers prend (`types: [image/png, image/jpeg]`), tels que l'hôte les nomme. Un fichier d'un autre type refuse l'appel avant tout envoi, avec `file_type_refused`, après `not_found` et avant `file_too_large` : un PDF ne part pas comme une image.
- `first`, facultatif, place un objet avant ceux des fichiers, dans la même liste, pour un tiers qui y prend un texte et des fichiers (la consigne d'un modèle, puis ses images) : `first: { argument: prompt, item: { type: text, text: "{value}" } }`. Son gabarit porte exactement une fois `"{value}"`, le texte de l'argument, posé tel quel : un texte qui ressemble à un marqueur n'en est pas un. Le texte et la liste des fichiers sont requis tous deux, et ce texte n'a pas d'autre place.
- `max_bytes` borne le total des octets décodés des fichiers de l'argument, pour un appel. Il est facultatif, va de 1 à 26 214 400 (25 Mio) et vaut 4 194 304 (4 Mio) par défaut ; les bornes de tous les arguments d'une fonction ne dépassent pas 25 Mio ensemble. Au-delà, l'hôte refuse l'appel avant tout envoi, avec `file_too_large`, le code d'un fichier rendu trop gros ; le tiers garde sa propre borne.
- La sémantique est celle de `call.files` : l'hôte lit chaque fichier sous l'identité de l'appelant, un fichier en transit à lui ou un fichier joint à une page qu'il lit ; un identifiant inconnu est refusé comme inconnu (`not_found` chez oto-core) ; il consomme un fichier en transit après un envoi réussi seulement, jamais un fichier de page ; il n'écrit jamais le contenu dans un résultat ni au journal ; un argument absent ne part pas.
- La fabrique refuse (règle 29, [fabrique](fabrique.md)), dans cet ordre : un argument placé ni dans la table `body` ni en corps entier, même s'il l'est en query, en en-tête ou dans le chemin (`inline_file_not_placed`) ; une fonction qui a aussi `call.files` (`inline_file_multipart`) ; `GET` ou une méthode sans corps, comme pour `call.files` (`inline_file_method`) ; une fonction paginée (`inline_file_paginated`) ; un argument qui n'est ni un texte ni une liste de textes bornée par `maxItems`, ou qu'`encode` nomme (`inline_file_argument_type`) ; un gabarit vide, sans `{base64}` ou qui le porte deux fois, ou qui contient un marqueur inconnu ou inséré dans un texte (`inline_file_template`) ; un élément de tête dont le texte ou la liste n'est pas requis, devant un fichier seul, ou dont le gabarit ne porte pas `{value}` exactement une fois (`inline_file_first`) ; `max_bytes` hors de ses bornes (`inline_file_max_bytes`). Le schéma porte la forme, la règle le reste. L'argument du corps entier qui porte un fichier n'est pas un objet strict, contrairement à la règle 20 : le corps est l'objet que bâtit son gabarit.
- Les cas communs (`connectors/_cases/inline_file.yaml`, sortis en `ts/src/inline-file-cases.ts`) disent, sur des appels simulés avec un faux magasin de fichiers, la requête envoyée (un fichier seul dans une table plate, une liste dans une table emboîtée à côté d'une constante, le corps entier, un argument absent), les fichiers consommés, les refus d'un appel (`file_too_large`, `not_found`) et une fonction refusée par code de la règle 29.

**Compatibilité des épingles.** Une description qui déclare `call.inline_files` exige un oto-core qui l'exécute : un paquet antérieur ne connaît pas la clé. Elle n'est épinglée qu'avec lui, l'épingle de ce dépôt et celle d'oto-core montant ensemble.

### Un fichier rendu

```yaml
# Une téléphonie dont la fiche d'un appel porte l'adresse signée de son enregistrement (une heure).
- name: get_call_recording
  class: read
  description: >-
    Get the audio recording of one call as a file of yours, kept 24 hours:
    the answer gives its file id, to pass as is to a function that takes a
    file (a transcription). Never a link.
  call: { method: GET, path: "/v1/calls/{call_id}" }
  output:
    file:
      from: url                    # body, url, base64, base64url ou json
      path: call.recording         # le champ de la réponse JSON qui porte l'adresse
      types: { mp3: [audio/mpeg, audio/mp3] }
      name: { template: "call-{call_id}-recording.mp3" }
# Une téléphonie qui rend l'audio pour corps, derrière l'authentification du compte :
  output: { file: { from: body, types: { wav: [audio/wav, audio/x-wav, audio/wave], mp3: [audio/mpeg] },
                    name: { header: Content-Disposition, template: "recording-{recording_id}.wav" } } }
# Un service qui rend sa transcription en JSON : la branche `data.result` devient le fichier.
  output: { file: { from: json, path: data.result, name: { template: "transcription-{transcription_id}.json" } } }
# Un routeur d'emails qui rend le HTML d'un modèle dans un champ texte de sa réponse JSON : la chaîne devient le fichier.
  output: { file: { from: text, path: htmlContent, types: { txt: [text/plain] }, name: { template: "template-{template_id}.txt" } } }
```

- `from`, où sont les octets : `body`, le corps de la réponse (une réponse binaire) ; `url`, une adresse que porte la réponse JSON au chemin pointé `path`, téléchargée aussitôt ; `base64` ou `base64url`, les octets encodés dans un champ de la réponse JSON, au chemin `path` ; `json`, la réponse JSON elle-même, ou sa branche au chemin `path`, facultatif ; `text`, une chaîne de la réponse JSON, désignée comme pour `json`, écrite telle quelle. La réponse JSON qui porte l'adresse ou l'encodage ne sort jamais : ni rendue, ni journalisée. Le client Python rend le fichier à son consommateur, qui le range où il veut.
- `from: json` : un résultat trop gros ou trop riche pour être rendu à l'agent (une transcription, un export) devient un fichier. Le fichier est la réponse entière, ou, sous `path`, sa branche, lue comme tout chemin d'un fichier rendu (des clés séparées par des points, un indice de liste en nombre : `pages.1` ; une liste n'est pas traversée, `pages.text` ne désigne rien), par le même code que `url` et `base64` de chaque côté. Il est écrit en JSON comme l'écrit l'hôte, `JSON.stringify` de ce que lit `JSON.parse` : sans espace, en UTF-8, un nombre lu en double (`1.0` s'écrit `1`, `1.5e16` `15000000000000000`, un entier au-delà de 2⁵³ arrondi), les clés qui sont des indices de tableau d'abord, une clé en double gardant sa dernière valeur ; la lib Python l'écrit à l'identique. Son type est `application/json` : `types` est refusé. Son nom est son gabarit seul, qui finit par `.json` : ni `header`, ni `name.path`. `max_bytes` va de 1 octet à 4 Mo (4 194 304, la borne d'une réponse JSON chez l'hôte d'oto 2), 4 Mo par défaut, et borne le fichier écrit ; une réponse de plus de 4 Mo est refusée (`file_too_large`) avant d'être lue. Un chemin qui ne mène à rien, ou à une valeur nulle, une chaîne, une liste ou un objet vides (la réponse entière comprise) refuse le fichier (`file_missing`) : jamais un fichier vide ; `0` et `false` sont des fichiers. Une réponse qui n'est pas du JSON (`NaN` compris) est illisible (`file_unreadable`). `auth` n'a pas de sens ; `expect` vaut, la réponse étant du JSON.
- `from: text` (décidé le 2026-12-15) : un texte que le tiers rend dans un champ de sa réponse JSON (le HTML d'un modèle d'email, de 10 à 20 Ko) devient un fichier, au lieu d'entrer dans le contexte de l'agent. La branche se désigne comme pour `json` : la réponse entière, ou, sous `path`, facultatif, sa branche, lue par le même code ; la réponse est lue comme pour `json` (4 Mo au plus, sinon `file_too_large` avant lecture ; illisible, `file_unreadable`). La branche doit être une chaîne : ses caractères sont écrits tels quels en UTF-8, comme les écrit `TextEncoder` (un demi-codet UTF-16 isolé devient U+FFFD), sans guillemets ni échappements JSON. Absente, nulle ou vide, elle refuse le fichier (`file_missing`) ; toute autre valeur, un nombre, `false`, une liste ou un objet, est illisible (`file_unreadable`) : jamais une valeur écrite en JSON sous un nom de texte. `types` est exigé, comme pour les sources autres que `json`, et ne déclare que des types de texte, `text/*` ou `application/json` (`file_text_types`) ; un type qu'un navigateur rend en page ou exécute (`text/html`, `text/xml`…) reste refusé par la règle commune, et le HTML d'un modèle se range en `.txt`, `text/plain`. Le type annoncé de la réponse, celui d'un JSON, n'est pas contrôlé. Le nom suit les règles communes : le gabarit, un champ de la réponse (`name.path`), l'argument `{file_name}` ; jamais `name.header`. `max_bytes` va de 1 octet à 4 Mo, 4 Mo par défaut (`file_text_max_bytes`), et borne les octets écrits. `auth` n'a pas de sens ; `expect` vaut.
- `auth` (`from: url` seulement) : `none` par défaut, une adresse signée portant sa propre signature et ne recevant aucun secret ; `account`, l'authentification du compte, posée seulement si l'adresse est à la même origine (schéma, hôte, port) que `base_url` résolue, sinon l'appel est refusé sans rien télécharger.
- `origin` (`auth: account` seulement ; proposé le 2026-12-28) : un tiers qui sert ses fichiers d'un autre hôte que son API, et y exige le même jeton. Elle REMPLACE l'origine de `base_url` pour ce téléchargement, sans s'y ajouter : un seul hôte reçoit l'authentification. C'est une constante, `https://` et un nom d'hôte exact d'au moins deux segments, en minuscules ASCII : ni port, ni chemin, ni identifiants, ni joker, ni argument, ni point final, jamais une adresse IP (`file_origin_malformed`) ; hors `auth: account`, elle est refusée (`file_origin_not_account`). L'adresse reçue commence par elle, suivie de `/`, sans barre oblique inverse ni caractère de contrôle, et s'analyse à cette même origine ; sinon `file_foreign_origin`, avant tout téléchargement. Les fonctions qui en déclarent une forment une liste fermée (`FILE_ORIGINS`, `tests/test_fabrique.py`) : en ajouter une demande une relecture de sécurité. Un hôte antérieur à la clé refuse la description, il ne l'ignore pas ; un connecteur privé (Custom API) n'en déclare pas, son profil refusant `output.file`.
- `within` (`from: base64` et `base64url` seulement, sinon `file_within_source` ; proposé le 2026-12-29) : les octets sont dans un élément de liste dont le tiers ne fixe pas la place. La réponse d'un modèle est une liste d'étapes, puis de blocs : une réflexion peut précéder l'image, et un indice écrit dans `path` prendrait un jour le mauvais bloc. Chaque étape de `within` lit la liste au chemin pointé `list` (de la réponse entière, puis de l'élément de l'étape d'avant) et prend son DERNIER élément qui soit un objet dont chaque clé de `last` vaut exactement le texte dit et d'où les étapes suivantes mènent à un élément (un texte rendu après l'image, dans une étape à part, ne la cache pas) ; `path` part de l'élément obtenu, `name.path` toujours de la réponse entière. Ni liste ni élément : `file_missing`. Exemple : `within: [{ list: steps, last: { type: model_output } }, { list: content, last: { type: image } }]`, `path: data`. Une clé à part, et non une écriture de plus dans `path` : un hôte qui ne la connaît pas refuse la fonction à la déclaration, au lieu de ne rien trouver après un appel facturé. Elle n'est épinglée qu'avec un oto-core qui l'exécute.
- `types` : les extensions que la fonction peut rendre, chacune avec les types MIME que le tiers peut annoncer, le premier étant celui du fichier rangé. Une réponse dont le type annoncé (`Content-Type`, sans ses paramètres) n'est ni l'un des types MIME de l'extension retenue pour le nom, ni `application/octet-stream` ou `binary/octet-stream`, ni absent, est refusée : une page d'erreur HTML ou un JSON sous un 200 ne passe pas pour le fichier. Chez l'hôte, le type d'un fichier vient de l'extension de son nom ; chaque extension déclarée est donc un type du paquet d'oto 2, au même premier type MIME (vérifié par l'hôte à la déclaration), jamais un type qu'ouvre le lecteur propre à un hôte.
- `name`, essayé dans cet ordre : `header` (un en-tête de la réponse ; `Content-Disposition` se lit selon la RFC 6266, `filename*` avant `filename`), `path` (un champ de la réponse JSON), puis `template`, exigé, un gabarit sur les arguments requis de l'entrée (`{call_id}`) qui finit par une extension de `types`, ou par l'argument `{file_name}` (« Un nom recopié par l'agent », ci-dessous). Le premier nom dont l'extension est déclarée l'emporte. Un nom se réduit à son dernier segment, sans caractère de contrôle, 255 caractères au plus. Son extension se lit en minuscules (`Facture.PDF` est un `pdf`), et le nom se garde tel quel ; un nom sans point après son premier caractère (`.pdf`, `facture`) n'a pas d'extension.
- `max_bytes` : de 1 octet à 50 Mo (52 428 800, le plafond d'un fichier chez l'hôte d'oto 2), 50 Mo par défaut (4 Mo pour `from: json` et `from: text`) ; un fichier vide est refusé. Un `Content-Length` au-delà fait refuser avant toute lecture ; sinon les octets se comptent à la lecture, arrêtée au premier qui passe la borne. Une réponse en base64 se lit jusqu'à la taille encodée de `max_bytes`, au-delà des 4 Mo d'une réponse JSON ordinaire.
- Délai : celui de la fonction (`timeout_s`) vaut pour chaque requête, le téléchargement compris, lecture du corps comprise. Durée : 24 heures, celle de tout fichier en transit ; la description ne la change pas.
- L'adresse téléchargée (`from: url`) : `https` seul, sans identifiants, vers un hôte qui ne résout jamais vers une adresse interne, aucune redirection suivie ; elle n'apparaît dans aucun résultat, message ni journal.
- Refus, rien n'étant gardé : champ d'adresse ou d'encodage absent ou vide, ou branche JSON absente ou vide (le tiers n'a pas de fichier), branche d'un texte qui n'est pas une chaîne (`file_unreadable`), téléchargement refusé (statut hors 2xx : une adresse expirée se relit en rappelant la fonction), trop gros, type annoncé refusé, encodage illisible, délai dépassé, adresse d'une autre origine sous `auth: account`, nom recopié par l'agent à une extension non déclarée (`file_extension_refused`). Les refus de la fonction et la table d'erreurs valent pour l'appel à l'API ([erreurs](signal-de-refus.md)). Le vocabulaire de chaque côté est dans sa conception : oto-pkg, « Fichiers rendus par un tiers » ; [fabrique](fabrique.md), « Un fichier dans le client Python ».
- `output.file` est exclusif des autres formes d'`output` (`items`, `strip`, `keep`, `projection`, `schema`), jamais sur une fonction paginée, asynchrone ou relève d'un travail asynchrone, mais admis sur une fonction longue ([travaux longs](travaux-longs.md)), dont le fichier vient du même appel. La fabrique juge le reste par sa règle 17 ([fabrique](fabrique.md)) : `path` selon `from`, `auth` hors `from: url`, les contraintes de `from: json` et de `from: text`, `header` avec un `from` en base64, le gabarit, les extensions (1 à 16 minuscules ou chiffres), les types MIME (bien formés, sans paramètre, jamais un type qu'un navigateur rend en page ou exécute : `text/html`, `image/svg+xml`, XML, JavaScript, sauf l'exception ci-dessous), `max_bytes`, `expect` avec `from: body`. Ses douze codes (`file_output_not_alone`, `file_auth_not_url`, `file_json_types`, `file_json_name`, `file_json_max_bytes`, `file_text_types`, `file_text_max_bytes`, puis les cinq d'un nom recopié par l'agent : `file_name_prefix_not_constant`, `file_name_optional`, `file_name_not_text`, `file_name_unbounded`, `file_name_too_long`), les mêmes des deux côtés, sont jugés avant les autres refus de la règle, dans cet ordre ; les cas communs (`connectors/_cases/file.yaml`) portent une fonction refusée pour chacun.
- **Un texte annoncé en `text/html`** (2026-12-28) : des services servent ainsi leurs textes bruts. `types: { txt: [text/plain, text/html] }` l'admet, pour `txt` seul, jamais en premier, avec `from: body` et sous une `session_login` à `closed_page` ([compte](compte.md)), sans quoi une page de connexion passerait pour le texte. Seule l'annonce change : le fichier reste un `.txt`, rangé et servi en `text/plain`, jamais rendu en page.
- **Un mot à la place du document** (2026-12-28) : un refus de la fonction porte `body: { text: … }` sous un statut 2xx ([erreurs et signal de refus](signal-de-refus.md)) ; le refus nommé part et aucun fichier n'est rangé.
- **Un texte qui n'est pas de l'UTF-8** (2026-12-28) : `fallback_encoding: windows-1252`, seule valeur, avec `from: body` et des types `txt`, `csv` ou `md` seulement. Un corps qui n'est pas de l'UTF-8 valide se convertit en UTF-8 avant d'être rangé, selon la table WHATWG (les cinq octets sans signe valent le caractère de contrôle de même numéro) ; de l'UTF-8 valide ne change pas. `max_bytes` vaut pour ce qui est reçu et pour le texte converti (`file_too_large`). Un corps à octet nul, ou à marque d'ordre UTF-16, est rangé tel quel et reste illisible, comme sans repli. Le refus `body: { text: … }` se juge avant la conversion. Le client Python convertit de même ([fabrique](fabrique.md)). Cas communs : `connectors/_cases/text_encoding.json`.

### Un nom recopié par l'agent

*Validé par le mainteneur le 03/12/2026 (issue #332).* Certaines réponses ne disent ni le nom ni le type du fichier qu'elles portent : une pièce jointe de Gmail (`attachments.get` rend `{attachmentId, size, data}`, le nom est dans le message), le contenu d'un fichier de Drive (`alt=media` ne garantit pas de `Content-Disposition` nommé), un export de Drive (son extension dépend du format demandé). C'était la question ouverte « un fichier dont la réponse ne dit ni le nom ni le type (`gmail.get_attachment`…), qui demanderait un nom passé en argument ». Le gabarit du nom peut alors finir par l'argument `{file_name}`, que l'agent recopie de la réponse d'une autre fonction, au lieu d'une extension écrite :

```yaml
# Une pièce jointe de Gmail : le nom de la partie, lu dans get_message, recopié par l'agent.
- name: get_attachment
  input:
    type: object
    additionalProperties: false
    required: [message_id, attachment_id, file_name]
    properties:
      message_id: { type: string }
      attachment_id: { type: string }
      file_name: { type: string, minLength: 1, maxLength: 255, description: "filename of the same part, from the same read, copied as is." }
  call: { method: GET, path: "/users/me/messages/{message_id}/attachments/{attachment_id}" }
  output:
    file:
      from: base64url
      path: data
      types: { pdf: [application/pdf], png: [image/png], zip: [application/zip] }   # au plus juste
      name: { template: "{file_name}" }           # un préfixe constant reste admis : "export-{file_name}"
```

- **Déclaration.** Le gabarit ne le précède que d'un préfixe constant, qui ne cite aucun argument (`file_name_prefix_not_constant`) ; `file_name` est requis (`file_name_optional`), un texte, `type: string` (`file_name_not_text`), borné par `maxLength` (`file_name_unbounded`), de 255 au plus (`file_name_too_long`) ; ces cinq codes se jugent après les sept autres de la règle 17, dans cet ordre. Sa place est le nom du fichier : il ne va nulle part dans la requête (règle 1). Avec `from: json`, dont le nom finit toujours par `.json`, il est refusé (`file_json_name`). Tout autre gabarit sans extension déclarée reste refusé.
- **Ordre des sources.** Inchangé : `header`, puis `path`, puis le gabarit ; le premier nom dont l'extension est déclarée l'emporte. Un en-tête qui nomme le fichier passe donc avant le nom recopié.
- **À l'appel.** Le nom se réduit comme tout nom : dernier segment (`../a.pdf` donne `a.pdf`), aucun caractère de contrôle, 255 caractères au plus. Son extension, lue en minuscules, doit être l'une de `types` ; sinon l'appel est refusé, rien n'étant gardé : `file_extension_refused`, le septième refus nommé, le même des deux côtés. Le contrôle du type annoncé contre l'extension retenue ne change pas : un export demandé en texte et nommé `.pdf` est refusé (`file_type_refused`).
- **Les majuscules.** Une extension en majuscules passe, lue en minuscules : `Facture.PDF` est un `pdf`, et le nom se garde tel que l'agent l'a donné. C'est le cas courant des pièces jointes, et l'hôte d'oto 2 lit déjà l'extension d'un nom en minuscules (`fileExtension`) ; un refus ferait échouer l'agent sur un nom qu'il a recopié fidèlement.
- **Le texte servi** dit d'où recopier `file_name` : le nom de la partie lu dans `get_message` (Gmail), le `name` de `get_file` (Drive), ce nom avec l'extension du format demandé (export Drive).
- **Cas communs** (`connectors/_cases/file.yaml`) : un nom accepté, une extension non déclarée, un nom sans extension, un nom qui n'est qu'une extension (`.pdf`), une extension en majuscules, un nom à chemin réduit, un préfixe, un en-tête qui passe avant le nom recopié et un en-tête non déclaré qui y renvoie, un type annoncé qui contredit le nom ; une fonction refusée pour chacun des cinq codes, et une pour `from: json`.

**Compatibilité des épingles.** Une description qui se sert de `{file_name}` exige un oto-core qui l'exécute (oto-now/oto-core#263) : un paquet antérieur refuse la fonction à la déclaration (son gabarit ne finit pas par une extension déclarée). Elle n'est épinglée qu'avec lui, l'épingle de ce dépôt et celle d'oto-core montant ensemble. Un paquet qui ignorerait une clé qu'il ne connaît pas est le risque général que traite oto-now/oto-core#266, « Connecteurs : refuser à la déclaration une clé inconnue de request ».

### Contrôles

Le test du schéma fait refuser, pour les fichiers envoyés, cinq variantes (`files` vide, en liste, à argument vide, qui n'est pas un identifiant ou pas un texte) ; pour `multipart`, cinq (`form-data`, `mixed`, un booléen, une liste, un texte vide) ; pour le fichier dans un corps JSON, dix (`inline_files` vide ou en liste, argument qui n'est pas un identifiant, `item` absent, valeur emboîtée ou nulle, clé vide, `max_bytes` non entier ou en texte, clé inconnue) ; pour le fichier rendu, vingt-cinq (`from` inconnu ou absent, `types` absent ou vide, extension sans type, en majuscules, de plus de 16 caractères ou à point, type MIME à paramètres, mal formé, en majuscules ou en double, `name` absent ou vide, sans gabarit, gabarit vide, clé de nom inconnue, en-tête mal formé, `auth` inconnu, `max_bytes` nul, au-delà de 50 Mo, non entier ou en texte, chemin mal formé, durée déclarée : `transit_hours`, clé inconnue).

## Décisions et alternatives écartées

- **Le dépôt dans Drive en deux requêtes** (`uploadType=media`, le fichier seul pour corps, puis un `PATCH` du nom et du dossier) : écarté le 2026-12-03, au profit de `call.multipart: related`. Deux requêtes laisseraient un fichier sans nom à la racine quand la seconde échoue, et le corps brut n'est pas écrit non plus.
- **Une adresse d'envoi à part dans la description** (une seconde `base_url` pour `/upload`) : écartée le 2026-12-03. `base_url` devient l'hôte seul, `https://www.googleapis.com`, et chaque chemin dit `/drive/v3` ou `/upload/drive/v3` : le format ne change pas, et les adresses servies restent les mêmes.
- **Un fichier dans un corps JSON par une valeur de `encode`** (`encode: { attachments: base64 }`) : écarté dans la proposition du 2026-12-02, au profit d'une clé à part, `call.inline_files`. `encode` transforme un argument que l'agent donne, sans rien lire d'autre ; un fichier passe par l'hôte, qui le lit sous l'identité de l'appelant, le borne, le consomme après l'envoi et en tire son nom et son type. Ce sont des fonctions de l'hôte, pas un encodage de la valeur donnée, et le texte servi doit dire de l'argument qu'il est un identifiant de fichier.
- **Une interpolation dans le gabarit** (`"name": "{name}.pdf"`, `"data:{type};base64,{base64}"`) : écartée dans la proposition du 2026-12-02. Un marqueur est une valeur entière : le gabarit reste une table que les deux moteurs remplissent à l'identique, sans échappement ni grammaire à partager, et les cas connus n'en ont pas besoin. À rouvrir avec un tiers qui l'exige.

- **Un `type: file` dans le schéma d'entrée** (ou un mot-clé propre, `x-file`) : écarté le 2026-10-19. L'entrée est un JSON Schema 2020-12 servi et validé tel quel par un validateur standard, qui refuse un type inconnu ; un argument fichier y est un texte, l'identifiant, et c'est sa place, `call.files`, qui le dit fichier.
- **Les octets en base64 dans un argument, ou une adresse à télécharger** : écartés le 2026-10-16. Les octets passeraient par le contexte de l'agent ; une destination ne reçoit qu'un identifiant de fichier de l'hôte.
- **Rendre à l'agent l'adresse signée du tiers, ou les octets en base64** : écarté par le mainteneur le 2026-10-21. L'agent abîme l'adresse en la recopiant (refus 400 ou 403 du tiers, sans cause lisible), elle expire, elle donne le fichier à qui la détient et entrerait en clair au journal de l'appel suivant. Les lectures qui rendaient de telles adresses les retirent (`output.strip`) et l'audio se rend par une fonction à sortie fichier.
- **Un bloc `response` ou une sortie nommée à côté d'`output`** : écarté le 2026-10-21. Un fichier est une forme d'`output`, exclusive des autres.
- **Le type du fichier pris du `Content-Type` du tiers, ou une liste de types MIME seule** : écarté le 2026-10-21. L'hôte décide le type par l'extension du nom ; le type annoncé ne sert qu'à refuser ce qui n'est manifestement pas le fichier.
- **Une durée de transit déclarée par la fonction** (`transit_hours`) : écartée le 2026-10-21. La durée est une règle de stockage et de quota de l'hôte, une seule pour tout fichier en transit ; un fichier à conserver plus longtemps se garde sur une page.
- **Des types réservés au transit, ou ouverts par un hôte** (`registerReaders`) : écartés le 2026-10-21. Les types audio (`mp3`, `wav`, `m4a`, `ogg`) entrent dans les types du paquet d'oto 2, pour tout fichier ; un type ouvert par un hôte ne vaut pas pour une description partagée, qui les sert tous.
- **Un plafond au-delà de 50 Mo pour un enregistrement** : écarté le 2026-10-21. Un WAV de téléphonie non compressé passe 50 Mo vers 55 minutes, un MP3 vers plusieurs heures ; au-delà, le refus `file_too_large`.
- **Un nom recopié par l'agent sans contrôle de son extension**, ou corrigé (extension ajoutée, remplacée) : écarté dans la proposition du 2026-12-03. Le nom décide du type chez l'hôte ; une extension hors de `types` est refusée avec son code, `file_extension_refused`, et l'agent rappelle la fonction avec le bon nom.
- **Le type tiré d'un argument (`mime_type`) plutôt que du nom** : écarté dans la proposition du 2026-12-03. L'hôte décide le type par l'extension du nom, partout ; un second chemin vers le type serait une deuxième vérité à garder d'accord avec la première.
- **Refuser une extension en majuscules** : écarté dans la proposition du 2026-12-03 (« Un nom recopié par l'agent », « Les majuscules »).
- **Le texte d'un champ écrit par `from: json`** : écarté le 2026-12-15. Le fichier serait la chaîne en JSON, entre guillemets et échappée (`"<p>…<\/p>\n"`), typé `application/json` : illisible pour le script qui l'ouvre. `from: text` écrit la chaîne elle-même.
- **Servir le HTML d'un modèle en `text/html`**, ou ouvrir les types de page à `from: text` : écarté le 2026-12-15. La règle de la décision du 2026-10-21 reste entière : un fichier rendu par un connecteur n'est jamais un type qu'un navigateur rend en page ou exécute ; le HTML se range en `text/plain`, que l'hôte sert sans le rendre.
- **Un texte d'un type quelconque** (`types` libre avec `from: text`) : écarté le 2026-12-15. Les octets écrits sont une chaîne en UTF-8 ; un type binaire (`application/pdf`) rangerait un texte sous un type qu'il n'est pas (`file_text_types`).
- **Suivre les redirections d'une adresse de téléchargement** : écarté à l'étape 1 le 2026-10-21. L'adresse directe suffit aux cas connus ; chaque saut serait une adresse de plus à garder, et l'authentification ne devrait pas le suivre. À rouvrir avec une description qui en a besoin.

## Sécurité et confidentialité

- Une adresse que rend un tiers pour télécharger un fichier est un jeton porteur : consommée par l'exécution, gardée comme une adresse saisie (`https`, jamais un hôte interne, aucune redirection), jamais rendue, citée dans un message ni journalisée. L'authentification du compte ne la suit que sous `auth: account` et vers l'origine de l'API, ou vers la seule `origin` que déclare la description : le secret ne part jamais vers un autre hôte. L'hôte d'une `origin` appartient au tiers ; tenu par une autre société, il se nomme à la personne avant qu'elle connecte son compte.
- Un fichier envoyé est lu sous l'identité de l'appelant ; un identifiant d'autrui est refusé comme inconnu.
- Un fichier `from: text` porte un texte que le tiers rend, souvent du HTML : son type est celui que déclare la description, un type de texte, jamais `text/html` (règle 17) ; l'hôte le range et le sert sans le rendre en page. La chaîne ne passe jamais par le contexte de l'agent, qui ne reçoit que l'identifiant du fichier.
- Un nom recopié par l'agent (`{file_name}`) décide du type sous lequel l'hôte range le fichier : c'est l'agent, et non le tiers, qui choisit l'extension. Pour une pièce jointe de Gmail, aucun `Content-Type` ne permet de recouper (les octets viennent d'un champ en base64url). C'est acceptable parce que `types` n'admet jamais un type qu'un navigateur rend en page ou exécute (HTML, SVG, XML, JavaScript : règle 17) : au pire, des octets sont rangés sous un type de document ou d'image qu'ils ne sont pas, et le lecteur de l'hôte échoue à les lire. Une description qui s'en sert garde sa liste `types` au plus juste (Gmail : documents, tableurs, texte courant, images, archives ZIP). Le nom ne sort jamais du dernier segment et ne porte aucun caractère de contrôle.

## Écart avec le code

- Oto-core exécute `call.files` (relu à son commit d26f513, `multipart.ts`) et `output.file` hors `from: json` (relu à son commit f14aa1b, `file-output.ts`). Il n'exécute pas encore `from: json` : un paquet antérieur le refuse à la déclaration ; une description qui le déclare n'est épinglée qu'avec un paquet qui l'exécute.
- `from: text` (2026-12-15) est écrit ici (schéma, règle 17, sorties, cas communs, lib) mais pas encore dans oto-core : un paquet antérieur refuse `from: text` à la déclaration (`from must be body, url, base64, base64url or json`). Une description qui s'en sert, `brevo.get_template_file` (brevo 2.1.0) la première, ne s'épingle qu'avec un oto-core qui l'exécute.
- `call.inline_files` est écrit ici (schéma, règle 29, sortie TypeScript `RequestSpec.inlineFiles`, cas communs) ; oto-core ne l'exécute pas encore, et le moteur Python non plus : il refuse la fonction avant tout envoi (`Unsupported`). Aucune description ne le déclare encore ; les pièces jointes des courriels de `brevo` et de `microsoft_app` y passeront une fois oto-core prêt, et `origami.upload_documents` pourra suivre.
- Le nom recopié par l'agent (`{file_name}`, 2026-12-03) est écrit ici (règles 1 et 17, cas communs, `oto/connectors/files.py`) ; oto-core ne l'exécute pas encore (`nameProblem` refuse le gabarit, `file-output.ts` n'a pas `file_extension_refused`) : oto-now/oto-core#263. `gmail` 2.0.0 (`get_attachment`) et `google_drive` 1.1.0 (`download_file`, `export_file`) s'en servent : ils ne s'épinglent qu'avec un oto-core qui l'exécute.
- `call.multipart` est écrit ici (schéma, règle 30, sortie TypeScript `RequestSpec.multipart`, cas communs) ; oto-core ne l'exécute pas encore, et le moteur Python non plus : il refuse la fonction avant tout envoi (`Unsupported`). `google_drive.upload_file` (version 1.2.0) et `google_drive.update_file_content` (version 1.3.0, `PATCH` sur l'adresse du fichier, métadonnées vides) le déclarent ; elles ne sont servies qu'une fois oto-core prêt.
- Les pièces jointes d'un message construit (`call.message`, [corps d'une requête](corps-de-requete.md), « Un message construit ») suivent la sémantique de `call.files` ; oto-core ne l'exécute pas encore, et le moteur Python le refuse (`Unsupported`). `gmail.create_draft` et `update_draft` (gmail 2.1.0) s'en servent.
- Le corps brut (le fichier seul pour corps) n'est pas écrit.
- La lib écrit le fichier rendu (`oto/connectors/files.py`) mais n'a pas de sortie Python générée qui enverrait un fichier ; la forme prévue est dans [fabrique](fabrique.md). Des clients écrits à la main rendent encore leurs octets sans `file_output`.
- `aircall` et `allo` : que les adresses d'enregistrement soient signées par leur propre query, le type que sert le stockage et le format réel se vérifient au premier essai réel, avant toute publication. `aircall` rend encore les adresses audio des messages d'une ligne (`messages.welcome`, `messages.voicemail`…, `list_numbers`, `get_number`), à revoir.

## Questions ouvertes

- Le corps brut (le fichier seul pour corps, son nom dans un en-tête : téléversement de média), décidé le 16/10 et pas encore écrit, faute de description qui l'attende.
- Les types qu'un tiers admet (une pièce comptable : PDF ou image), que la description ne dit pas et que le tiers refuse à l'envoi.
- Des métadonnées emboîtées dans un corps multipart/related (la règle 22 refuse une table emboîtée à côté de `files`, alors que la première partie est du JSON), à ouvrir avec un tiers qui en a besoin.
- Une réponse CSV, à rendre en fichier (`lemlist`) ; une sortie audio générée en octets ou en base64 (`elevenlabs`).

## Historique

- 2026-10-16 : type fichier et corps multipart ; un fichier passe par un identifiant de l'hôte, jamais en octets ni en adresse — décidé par le mainteneur (source : revue des connecteurs d'oto 2 du 16/10).
- 2026-10-19 : fichiers en entrée : `call.files`, l'argument qui porte l'identifiant d'un fichier en transit de l'appelant ; les entrées de `body` en sont les parties texte ; lu sous l'identité de l'appelant, consommé après un envoi réussi seulement ; le type fichier dit par la place de l'argument ; règle 14 de la fabrique, sortie TypeScript `request.files` — choix du projet (source : décision du mainteneur du 16/10).
- 2026-10-21 : le fichier rendu : `output.file` (`from`, `path`, `auth`, `types`, `name`, `max_bytes` jusqu'à 50 Mo) ; l'adresse ou l'encodage du tiers jamais rendu ni journalisé ; règle 17 ; durée de 24 h pour tous, non déclarable ; types audio admis par le paquet d'oto 2 ; aucune redirection suivie — décidé par le mainteneur (source : chantier « fichier », étape 1).
- 2026-10-22 : le fichier JSON : `output.file.from: json`, la réponse JSON ou sa branche, écrite comme l'écrit l'hôte, 4 Mo au plus ; cinq codes de la règle 17 — décidé par le mainteneur.
- 2026-10-22 : `output.file` admis sur une fonction longue — décidé par le mainteneur.
- 2026-10-23 : un argument fichier admet aussi un fichier joint à une page que l'appelant lit (son lien `/f/<id>`), jamais consommé ; le texte servi le dit — choix du projet, qui applique une règle d'oto-core (source : oto-pkg, docs/conception/connecteurs-et-comptes.md, « Fichiers envoyés à un tiers »).
- 2026-11-03 : sorti de la note « Format de description » lors de son redécoupage en documents par sujet ; les résumés par connecteur sortent pour la carte du parc et l'en-tête de chaque description — décidé par le responsable produit (source : demande de rationalisation des connecteurs).
- 2026-12-02 : un fichier dans un corps JSON : `call.inline_files`, un argument placé au corps, chaque identifiant devenu l'objet d'un gabarit (`{name}`, `{type}`, `{base64}` en valeurs entières), `max_bytes` de 1 octet à 25 Mio, 4 Mio par défaut ; la sémantique de `call.files` ; règle 29, sortie TypeScript `RequestSpec.inlineFiles`, cas communs `connectors/_cases/inline_file.yaml` — décidé par le mainteneur (source : issue #327).
- 2026-12-03 : un nom recopié par l'agent : le gabarit du nom peut finir par l'argument `{file_name}` (après un préfixe constant seulement ; requis, un texte, `maxLength` de 255 au plus ; cinq codes de la règle 17), placé au nom du fichier (règle 1) ; à l'appel, son extension lue en minuscules, l'une de `types`, sinon `file_extension_refused`, septième refus nommé ; premières descriptions : `gmail.get_attachment` (gmail 2.0.0, contrat changé : un argument requis de plus, un identifiant de fichier rendu au lieu de `{size, data}`), `google_drive.download_file` et `export_file` (google_drive 1.1.0) ; compatibilité d'épingle : une description qui s'en sert exige un oto-core qui l'exécute — décidé par le mainteneur (source : issue #332).
- 2026-12-03 : un corps multipart/related : `call.multipart: related` à côté de `call.files`, la table `body` et ses constantes en JSON puis exactement un fichier, d'un argument requis ; la sémantique de `call.files` ; règle 30, sortie TypeScript `RequestSpec.multipart`, cas communs `connectors/_cases/multipart_related.yaml` ; premier usage `google_drive.upload_file` — décidé par le mainteneur (source : issue #333).
- 2026-12-03 : les pièces jointes d'un message construit (`call.message`, règle 31) : la sémantique de `call.files`, `max_bytes` comme `inline_files` — décidé par le mainteneur (source : issue #333).
- 2026-12-15 : le fichier texte : `output.file.from: text`, une chaîne de la réponse JSON, désignée comme pour `from: json`, écrite telle quelle en UTF-8 ; une valeur qui n'est pas une chaîne est illisible ; des types de texte seulement, les types de page toujours refusés ; 4 Mo au plus ; deux codes de la règle 17 (`file_text_types`, `file_text_max_bytes`) ; première fonction, `brevo.get_template_file` (brevo 2.1.0, le HTML d'un modèle en `template-<id>.txt`, `get_template` inchangée) — décidé par le responsable produit (source : retour RET-017 d'une organisation cliente).
- 2026-12-28 : `output.file.origin`, la seule origine qui reçoit l'authentification du compte quand le tiers sert ses fichiers d'un autre hôte que son API ; deux codes de refus à la déclaration, une liste fermée — proposé, à valider par le mainteneur.
- 2026-12-28 : `text/html` admis à l'annonce d'un `.txt`, sous une session à `closed_page` ; un mot à la place du document (`body: { text }`) — demandé à la relecture de `session_login`.
- 2026-12-28 : `output.file.fallback_encoding`, un texte en Windows-1252 converti en UTF-8 avant d'être rangé — choix du projet.
