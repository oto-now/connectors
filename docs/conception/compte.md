# Le compte d'un connecteur

- **Statut** : validé par le mainteneur le 29/09/2026 (issu du [format de description](format-de-description.md))
- **Dernière révision** : 2026-12-28

## Résumé

Le bloc `connector` d'une description dit ce qu'est un compte : les champs de son credential, ses réglages non secrets (région, adresse), son authentification, consentement OAuth d'une personne et compte de service compris, ses accès quand un même service s'ouvre par plusieurs (le compte de service d'une organisation ou la connexion d'une personne), et, pour un compte rattaché chez un tiers qui héberge les comptes de ses utilisateurs, l'identité de ce compte et les champs que fournit l'hôte. Le fichier nomme et décrit ; garder, chiffrer, rafraîchir et résoudre relèvent de l'hôte (oto-pkg : docs/conception/connecteurs-et-comptes.md). Les niveaux d'accès d'un consentement ont leur document : [niveaux d'accès](niveaux-d-acces.md).

## Contexte

- Une API tierce s'ouvre par une clé, un couple identifiant et mot de passe, un jeton d'application (client credentials), le consentement d'une personne (code d'autorisation) ou un compte de service : une clé privée qui signe une assertion, échangée contre un jeton, sans personne qui consente (Google, pour Search Console ou Analytics).
- Certains services ont un hôte par région (`us`, `eu`) ou par tenant, ou vivent sur une adresse propre à chaque installation (un standard téléphonique).
- Une messagerie hébergée (LinkedIn, WhatsApp…) tient les sessions de ses utilisateurs derrière une seule clé d'abonnement, celle de l'hôte : chaque compte n'y est qu'un identifiant.

## Objectifs et non-objectifs

- Décrire une fois, pour les deux langages, tout ce qu'il faut pour signer une requête et ouvrir un consentement.
- Un compte garde tous ses champs ; un réglage non secret est typé, vérifié à l'exécution, cité par un gabarit d'adresse.
- Hors objectif : porter un secret, un compte ou une activation. Le fichier nomme les champs, jamais une valeur.

## Conception

### Champs, réglages et adresses

Les champs de `connector` qui disent le compte : `auth` (le mode, ci-dessous), `credential` (sauf `none` et `oauth2_user` : `name`, `label`, `secret` booléen, `holder` ; un seul champ, secret, en `oauth2_jwt_bearer`), `settings` (facultatif), `account_identity` (facultatif), `base_url` ou `base_urls` (exclusifs ; aucun des deux quand toutes les fonctions sont `handwritten`).

Un compte garde tous les champs que déclare `credential` (les secrets chiffrés par l'hôte) et ses réglages, `settings` : `name`, `label`, `type`, et selon le type, `choice` (`choices`, liste fermée d'au moins deux valeurs, `default` facultatif qui en est une : `{ name: region, label: Data region, type: choice, choices: [us, eu], default: us }`), `text` (`pattern`, expression ancrée : `{ name: domain, label: Domain, type: text, pattern: "^[a-z0-9-]+$" }`) ou `url` (adresse `https://` libre, saisie par un admin : serveur d'un standard, site). Un réglage `url` peut déclarer `host`, l'expression ancrée que l'hôte entier satisfait ; sa valeur n'est alors que `https://` et cet hôte, en ASCII minuscule, sans identifiants, port, chemin, query ni fragment.

Un réglage n'est cité que par une adresse, un en-tête du connecteur ou un paramètre de query d'une fonction (`call.query_settings`), et tout réglage est cité. `base_url`, `token_url`, `authorize_url`, `identity.url` et `revoke.url` sont des gabarits : `https://{domain}.example.net` (domaine d'un tenant), `{server}/xapi/v1`, sans `/` final. Un réglage `url` (ou une valeur de `from_token`) ne se cite qu'en tête, à la place du schéma et de l'hôte ; un autre réglage, qu'après `https://`. `base_urls` et `token_urls` donnent une adresse à chaque valeur d'un `choice` (`{ setting: region, values: { us: …, eu: … } }`), quand les hôtes ne se déduisent pas l'un de l'autre. Un en-tête du connecteur (`connector.headers`) cite un réglage `choice` ou `text` de la même façon, n'importe où dans sa valeur, jamais un réglage `url` : `{ ZANALYTICS-ORGID: "{org_id}" }`, l'en-tête qui choisit l'organisation d'un compte ; l'exécution le résout sur les réglages du compte, comme une adresse, et une valeur qui ne porte que lettres, chiffres, `-` et `_` ne casse jamais un en-tête. Les en-têtes constants d'une fonction (`call.constants.headers`) ne citent rien. En query, une fonction associe un paramètre, sous son nom côté API, au nom d'un réglage `choice` ou `text`, sans gabarit : `query_settings: { userId: user_id }`, l'identifiant de compte qu'une API exige à chaque appel, à côté du jeton ; l'exécution envoie la valeur du compte à chaque requête, chaque page comprise, après les constantes et avant les arguments ; l'agent ne la donne pas, et un réglage sans valeur refuse l'appel avant tout envoi (règle 39 de la [fabrique](fabrique.md)). C'est une clé à part, non un gabarit dans `constants.query` : un hôte qui ne la connaît pas refuse la fonction, au lieu d'envoyer le gabarit tel quel. Un nom n'est déclaré qu'une fois parmi `credential`, `settings` et `from_token`. L'exécution garde ces adresses : `https` seul, jamais un hôte qui résout vers une adresse interne, aucune redirection suivie ; une valeur `text` ou `choice` ne porte que lettres, chiffres, `-` et `_`.

### Un réglage lu avec la clé

Proposé le 2026-12-31 après relecture de sécurité, à valider par le mainteneur. Une API met parfois dans chaque adresse un identifiant que son application n'affiche nulle part, et qu'elle rend à qui présente la clé. `read_from`, sur un réglage `text`, dit où le lire : personne ne le saisit, et l'agent ne le donne jamais.

```yaml
settings:
  - name: company_id
    label: Company ID
    type: text
    pattern: "^[A-Za-z0-9_-]{1,64}$"
    read_from:
      method: POST                                # ou GET, sans corps
      url: https://oauth.payfit.com/introspect    # fixe, sans gabarit
      body: { token: api_key }                    # nom côté API → champ du credential
      require: { active: true }                   # sans cette valeur exacte, la clé est refusée
      path: company_id
```

- **Où va la clé** : dans l'en-tête que dit `auth`, et dans les champs du corps que nomme `body` ; jamais dans l'adresse. L'hôte peut différer de celui de l'API : la fabrique tient la liste fermée des hôtes, un par connecteur (`READ_HOSTS`, règle 43). Ni l'hôte qui exécute, ni une organisation ne change l'adresse.
- **Pour une clé saisie seulement** : `bearer`, `basic`, `api_key` en en-tête, sans `holder: host` ni `account_identity`. Une définition Custom API n'a pas de réglages, donc pas de lecture.
- **Quand** : à la saisie de la clé, une seule requête, sans redirection suivie ni nouvel essai, avant toute écriture et hors de la transaction qui range la clé. La valeur, un texte ou un entier sûr écrit en texte, passe le contrôle d'une saisie. Un échec, une clé inactive ou une valeur mal formée refusent la clé ; rien n'est gardé, et l'ancienne clé reste.
- **Une clé d'une autre société** : refusée. Les partages et les droits tiennent au compte ; l'accepter ouvrirait les données d'une autre société aux personnes déjà autorisées. L'hôte compare à la valeur du compte au moment d'écrire, sous verrou, et la garde quand la clé est effacée. Le refus dit de créer un autre compte, et, si la première clé était la mauvaise, de supprimer celui-ci.
- **Ce qui ne sort pas** : ni la clé ni la réponse ne vont dans un refus, un journal ou un log.
- **Un hôte qui ne fait pas cette lecture** refuse la déclaration, au lieu de faire saisir la valeur.
- **Le moteur Python** porte la déclaration sans l'exécuter, exprès : son consommateur donne le réglage, et un client écrit à la main peut faire la lecture lui-même (celui de PayFit la fait). `tests/test_setting_read.py` le montre.

Cas communs : `connectors/_cases/setting_read.yaml`, la requête envoyée et le sort de chaque réponse (`key_refused`, `service_unavailable`, `setting_unreadable`).

### Les modes d'authentification

`auth.kind`, chaque secret nommant un champ de `credential`, jamais une valeur :
- `api_key` : `in` (`header` ou `query`), `name` (de l'en-tête ou du paramètre, jamais le nom d'un paramètre de query de la fonction), `key`, `prefix` en en-tête seulement : `{ kind: api_key, in: header, name: X-Claap-Key, key: api_key }` ;
- `bearer` (`token`) ; `basic` (`password`, et `username` facultatif : `Authorization: Basic base64(username + ":" + password)`, le texte encodé en UTF-8 ; sans `username`, l'identifiant est vide, `Basic base64(":" + password)`, pour un service qui prend sa clé seule en mot de passe : `{ kind: basic, password: api_key }`) ;
- `oauth2_client_credentials` : `token_url` ou `token_urls`, `token_request` (`json`, `form`), `client_auth` (`body` ou `basic` : où vont l'identifiant et le secret du client), `client_id`, `client_secret`, `scope` et `expires_in_default` facultatifs ;
- `oauth2_refresh_token`, le jeton de rafraîchissement que tient le compte, émis pour son propre client OAuth (un « self client » : l'éditeur fait créer le client et le jeton dans sa console, sans consentement mené par l'hôte) : `token_url` ou `token_urls`, `token_request`, `client_auth`, `client_id`, `client_secret` et `refresh_token`, trois champs du credential, `refresh_token` secret (règle 2), `expires_in_default` facultatif ; pas de `scope` (« Le jeton de rafraîchissement du compte », ci-dessous) ;
- `oauth2_user`, le consentement d'une personne (code d'autorisation) : `authorize_url`, `token_url` ou `token_urls` (corps en formulaire), `client_auth`, `scopes`, `authorize_params` (constantes, jamais un paramètre que pose l'hôte : `client_id`, `redirect_uri`, `state`…, ni `resource`), `pkce: S256`, `resource` (l'indicateur de ressource de la RFC 8707, ci-dessous), `refresh` (`refresh_token` avec `rotates` booléen, `exchange` avec `exchange: { grant_type, token_param }`, ou `none`), `expires_in_default`, `identity` (qui a consenti, pour nommer le compte), `from_token: [instance_url]` (champs de la réponse de jeton gardés avec le compte, citables par `base_url`) ; à la place de `scopes`, `access_levels` et `scope_implies`, les [niveaux d'accès](niveaux-d-acces.md) ;
- `oauth2_jwt_bearer`, un compte de service (RFC 7523) : `token_url`, `scopes`, `key` (« Le compte de service », ci-dessous) : `{ kind: oauth2_jwt_bearer, token_url: https://oauth2.googleapis.com/token, scopes: [https://www.googleapis.com/auth/webmasters.readonly], key: service_account_key }` ; à la place de `scopes`, `access_levels`, `scope_implies` et `default_level`, les [niveaux d'accès](niveaux-d-acces.md) ;
- `session_login`, l'identifiant et le mot de passe d'un compte utilisateur échangés contre un cookie de session, pour un service sans clé : `login_path`, `login` et `password` (deux champs du compte, le second secret), `session` (`path`, `pattern`), `expires_in` (`path`, `default`), `closed` et `closed_page` facultatifs, `in: cookie` (« La connexion par session », ci-dessous) ;
- `host_delegated`, le jeton que l'hôte qui exécute obtient pour la personne, au [profil hôte](profil-hote.md) seulement (règle 26) : `issuer` (l'émetteur, en https, tel que ses jetons le nomment), `resource` (l'audience, l'API décrite) ; aucun `credential`. L'hôte l'obtient par échange de jeton (RFC 8693) pour ses clients first-party, par le consentement de la personne pour les autres, sans repli de l'une à l'autre ;
- `none`.

Les modes OAuth (`oauth2_client_credentials`, `oauth2_refresh_token`, `oauth2_user`, `oauth2_jwt_bearer`) posent leur jeton en `Authorization: Bearer <jeton>`, ou derrière `prefix` quand l'API nomme un autre schéma : `prefix: "Zoho-oauthtoken "`, un nom de schéma (les caractères d'un jeton HTTP) suivi d'une espace, posé tel quel (`token_prefix` du schéma). Zoho documente `Authorization: Zoho-oauthtoken <access_token>` et ne cite jamais `Bearer` (https://www.zoho.com/analytics/api/v2/api-specification.html, « Authorization using OAUTH 2.0 »).

L'identité d'un `oauth2_user` est exigée : `identity: { function: get_me, path: userPrincipalName }`, une lecture sans argument requis, ou, quand l'API n'a pas de telle lecture, `identity: { url, path, scopes }` : une adresse complète en `https`, sans query, fixe ou qui commence par le réglage de l'adresse de connexion, hors de `base_url` (le service d'identité commun du fournisseur), lue en `GET` avec le jeton et sans argument, et les droits qu'elle exige, que le consentement demande à chaque niveau. `identity.subject`, facultatif, est le chemin, dans la même réponse, de l'identifiant que le fournisseur ne change jamais pour cette personne (`sub` en OpenID Connect), quand une adresse mail peut changer.

Retirer l'autorisation chez le fournisseur : `revoke: { url, token, client_auth, manage_url }`, facultatif, exige `identity.subject` (le schéma le refuse sans lui). L'hôte envoie à `url`, en `POST` et en formulaire, le jeton nommé par `token` (`refresh_token` ou `access_token`), dans le paramètre `token` (RFC 7009) ; `client_auth` vaut `body`, `basic`, ou `none` quand le fournisseur n'attend pas le client ; `manage_url`, facultatif, est la page où la personne retire elle-même cet accès. Les deux adresses sont en `https` ; `manage_url` est fixe, `url` l'est ou commence par le réglage de l'adresse de connexion. Un fournisseur peut retirer d'un coup tous les jetons qu'une personne a donnés à la même application, d'un connecteur à l'autre : `identity.subject` dit à l'hôte quels comptes partagent l'autorisation, pour ne pas en couper un qui reste. Sans `revoke`, l'hôte efface ses jetons et l'autorisation demeure chez le fournisseur.

### Ce que le fournisseur veut recevoir

Proposé le 2027-01-02. Un fournisseur s'écarte de la RFC 6749 : la description le dit, l'hôte ne le devine pas (règle 44).

```yaml
auth:
  token_request: json                             # le corps de chaque demande au point de jeton ; un formulaire sans elle
  token_headers: { X-Api-Version: "2026-12-01" }  # des constantes ; jamais un en-tête qui authentifie ou qui dit le corps
  no_scopes: true                                 # aucun droit : à la place de scopes ou d'access_levels
  granted_scopes_path: scopes                     # les droits accordés, une liste, à la place du texte scope
  identity: { introspect: "https://api.example.com/oauth/introspect", client_auth: body, path: user, subject: [hub_id, user_id], workspace: hub_domain, requires: [{ path: signed.person, equals: true }] }
  revoke: { url: "https://api.example.com/oauth/revoke", token: refresh_token, client_auth: body, request: form, token_type_hint: true }
```

- **Aucun droit** se dit : sans `scopes`, sans `access_levels` et sans `no_scopes`, la fabrique refuse.
- **`identity.introspect`** (RFC 7662) : un `POST` en formulaire de `token`, `token_type_hint` et du client. C'est le seul endroit hors du point de jeton et du retrait où part le secret du client : l'adresse est fixe, à l'hôte de `token_url`. Une réponse qui ne dit pas `active: true` ne nomme personne, et rien n'est rangé.
- **`identity.subject` en liste** : quand l'identifiant de la personne ne suffit pas (la même dans deux portails), ses valeurs ensemble désignent le compte ; toutes sont exigées.
- **`identity.workspace`** : le nom de l'espace, ajouté à celui du compte. L'hôte reprend le compte du même nom à chaque connexion : sans l'espace, une personne qui connecte son second espace remplacerait le premier.
- **`identity.requires`** : ce que la réponse d'identité doit dire, quelle que soit la forme de l'identité ; une constante à chaque chemin, comparée type compris. Un fournisseur qui sert deux sortes d'application (au nom de la personne, ou de tout l'espace) rend le même parcours pour les deux : une application de la mauvaise sorte donnerait à une personne ce qu'elle ne voit pas chez lui. Une valeur absente ou différente refuse la connexion, rien n'est rangé, et le message s'adresse à qui gère l'hôte.

### L'adresse de connexion d'un consentement

Un fournisseur dont chaque organisation a son propre hôte (le « My Domain » de Salesforce) se décrit par un réglage `url` en tête de ses adresses. Le secret de l'application, le code et les jetons ne vont alors qu'à cet hôte (règle 41) :

```yaml
auth:
  authorize_url: "{login_url}/services/oauth2/authorize"
  token_url: "{login_url}/services/oauth2/token"
  identity: { url: "{login_url}/services/oauth2/userinfo", path: preferred_username, subject: user_id, organization: organization_id, scopes: [id] }
  revoke: { url: "{login_url}/services/oauth2/revoke", token: refresh_token, client_auth: none }
  from_token: [instance_url]
settings:
  - { name: login_url, label: Login URL, type: url, host: "^[a-z0-9-]+\\.my\\.example\\.com$" }
```

- Le réglage déclare `host` : la liste des hôtes admis, jugés en entier, à la saisie et à chaque lecture. Un hôte de connexion commun à toutes les organisations n'y a pas sa place : il ne dit pas laquelle est visée.
- `authorize_url`, `token_url`, `identity.url` et `revoke.url` commencent toutes par ce réglage ; `base_url` par lui, ou par une valeur de `from_token`.
- Cette adresse appartient à l'application OAuth, pas au compte : l'hôte la fait saisir avec l'identifiant et le secret du client, et en changer demande de les ressaisir. L'agent ne la reçoit ni ne la donne.
- `identity.organization` est le chemin, dans la réponse d'identité, de l'identifiant de l'organisation chez le fournisseur. L'hôte garde le premier avec l'application et refuse un compte qui en donne un autre, ou aucun.
- Une valeur de `from_token` en tête de `base_url` porte, à chaque réponse de jeton (échange du code, renouvellement), le même hôte entier que l'adresse de connexion, une barre oblique finale près. Un autre hôte, ou la valeur absente : rien n'est gardé, et l'appel s'arrête sans envoyer le jeton. Elle est comparée, jamais suivie.
- Aucune redirection n'est suivie, et l'hôte ne résout jamais vers une adresse interne, comme pour toute adresse saisie.

### Un fournisseur à régions

Chez d'autres fournisseurs (Zoho), l'hôte dépend de la région du compte, et l'API n'est pas à l'hôte de connexion. Un réglage `choice` remplace alors l'adresse saisie, et chaque adresse est écrite par région (règle 41) :

```yaml
base_urls: { setting: region, values: { com: "https://api.example.com/v1", eu: "https://api.example.eu/v1" } }
auth:
  authorize_urls: { setting: region, values: { com: "https://login.example.com/auth", eu: "https://login.example.eu/auth" } }
  token_urls: { setting: region, values: { com: "https://login.example.com/token", eu: "https://login.example.eu/token" } }
  scope_separator: ","
  identity:
    urls: { setting: region, values: { com: "https://api.example.com/v1/users", eu: "https://api.example.eu/v1/users" } }
    query: { type: CurrentUser }
    path: users.0.email
    subject: users.0.id
    scopes: [users.read, organizations.read]
    organization:
      urls: { setting: region, values: { com: "https://api.example.com/v1/organizations", eu: "https://api.example.eu/v1/organizations" } }
      path: data.id
      more: info.more_records
  revoke:
    urls: { setting: region, values: { com: "https://login.example.com/revoke", eu: "https://login.example.eu/revoke" } }
    token: refresh_token
    client_auth: basic
  organization_header: X-Organization
settings:
  - { name: region, label: Region, type: choice, choices: [com, eu] }
```

- Ce réglage est le seul du connecteur, sans défaut : un administrateur le choisit avec l'application OAuth, et en changer demande de la ressaisir.
- Le secret, le code et le jeton de rafraîchissement ne vont qu'à l'hôte de connexion de la région. Le jeton d'accès va aussi à l'identité et à l'API. `from_token` est refusé : une adresse que rend le fournisseur n'est ni lue ni suivie.
- `identity.query` : des paramètres fixes, pour une API qui désigne la personne connectée par un paramètre. L'hôte les envoie tels quels à l'adresse d'identité, jamais à celle de l'organisation. Un hôte qui ne les connaît pas refuse la description : sans eux, la réponse peut nommer quelqu'un d'autre.
- `identity.organization` est un chemin dans la réponse d'identité, ou une seconde lecture (`urls`, `path`, `more`). Le chemin traverse les listes ; `more` vrai dit une liste partielle, dont rien n'est lu. Un compte de plusieurs organisations est refusé, sauf si chaque appel nomme celle déjà gardée.
- `organization_header` : l'en-tête où l'hôte pose, sur chaque appel, l'organisation gardée avec l'application. Aucune fonction ne le prend ni ne le pose, et rien ne part tant qu'aucune n'est gardée. Le moteur Python refuse un connecteur qui le déclare.
- `scope_separator: ","` : ce qui joint les droits à l'autorisation ; aucun droit ne le contient. Il vaut pour tout `oauth2_user`.

L'indicateur de ressource d'un `oauth2_user` (RFC 8707, décidé le 2026-11-24) : `resource: https://api.example.test`, une adresse `https` absolue, fixe (ni gabarit, ni fragment), une seule (la RFC en admet plusieurs, le format n'en déclare qu'une). Déclaré, l'hôte le pose d'un seul geste, tel quel, en paramètre `resource` à trois endroits : l'adresse d'autorisation, le corps de l'échange du code, et le corps de chaque renouvellement (`refresh_token`, ou `exchange`). Le poser à l'autorisation seule ne suffit pas : un émetteur OIDC rend un jeton opaque quand `resource` manque à la demande de jeton, même avec une « API par défaut » réglée et une autorisation qui le portait, et un JWT de la bonne audience quand le renouvellement le porte (essai réel du 2026-11-24). `resource` ne s'écrit jamais dans `authorize_params` (règle 2 de la [fabrique](fabrique.md)) : il n'y serait posé qu'à l'autorisation. Avec plusieurs accès, il vit dans l'`auth` de l'accès, comme le reste.

En `oauth2_user`, `credential` est interdit (le schéma le refuse) : les jetons du consentement ne sont pas des champs, et `client_id`/`client_secret` appartiennent à l'application OAuth (celle de l'hôte par défaut, celle de l'organisation si elle en pose une), pas au compte ni au fichier.

**Un compte, un accès.** Un compte se signe par un seul accès, jamais par deux jetons choisis par fonction ou par argument. Quand deux accès servent les mêmes fonctions, à la même adresse, avec la même table d'erreurs (Search Console par le compte de service d'une organisation ou par la connexion Google d'une personne), le connecteur les déclare tous deux (« Plusieurs accès », ci-dessous) ; chaque compte s'ouvre par l'un d'eux. Quand ils servent des fonctions ou des adresses différentes (le jeton du bot et celui d'un utilisateur Slack ; le courrier d'une boîte en accès d'application et l'accès délégué d'une personne chez Microsoft), ce sont deux connecteurs, chacun son compte.

### Plusieurs accès

`accesses` (décidé le 2026-11-19) remplace `auth`, `credential` et `modes` : une liste d'au moins deux accès, chacun `{ name, label, auth, credential, modes }`, `credential` suivant la règle de son `auth` (interdit en `oauth2_user` et `none`). Les fonctions, l'adresse, les réglages, la sonde et la table d'erreurs sont communs.

```yaml
connector:
  name: google_search_console
  base_url: https://searchconsole.googleapis.com
  accesses:
    - name: service_account
      label: Service account of the organization
      auth: { kind: oauth2_jwt_bearer, token_url: https://oauth2.googleapis.com/token, access_levels: …, default_level: read, key: service_account_key }
      credential:
        - { name: service_account_key, label: Service account key, secret: true }
      modes: [byo_org]
    - name: google_account
      label: Google sign-in of a person
      auth: { kind: oauth2_user, authorize_url: …, token_url: …, access_levels: …, identity: … }
      modes: [byo_user]
```

- **Le nom** de l'accès est gardé par l'hôte avec chaque compte : il dit, à chaque appel, comment ce compte se signe. Un compte ne change pas d'accès ; passer de l'un à l'autre, c'est connecter un autre compte.
- **Les niveaux d'accès** sont déclarés dans tous les accès ou dans aucun (2026-11-24 ; le schéma refuse un accès sans niveaux à côté d'un accès qui en a, à l'adresse de cet accès). Avec niveaux, chaque fonction déclare ses `scopes`, et ce sont les mêmes droits pour tous les accès ; chaque accès garde la sémantique de son mode : un consentement demande les droits du niveau, un compte de service les revendique. Sans niveaux, chaque accès ouvre tout le connecteur : un `oauth2_user` garde `scopes`, sa portée entière, et aucune fonction ne déclare de `scopes`. C'est le cas d'un service qui s'ouvre par la clé d'une organisation (`bearer`, `api_key`…) ou par la connexion OAuth d'une personne à une seule portée : une clé n'a pas de niveaux, et l'exigence d'en déclarer dans chaque accès l'excluait de `accesses`.
- **La fabrique** juge chaque accès comme un connecteur à un seul accès : le connecteur vu par cet accès (`auth`, `credential` et `modes` de l'accès à la place de `accesses`) passe les règles 2, 3, 5, 6, 7 et 8 ; un nom d'accès est unique (règle 25). Un refus nomme l'accès.
- **L'exécution** : l'hôte passe le nom de l'accès du compte à chaque appel ; un connecteur à plusieurs accès sans ce nom, ou avec un nom qu'il ne déclare pas, est refusé avant tout envoi, jamais rabattu sur un accès par défaut, sauf celui que la description marque d'origine ; un nom donné à un connecteur à un seul accès est refusé aussi.
- **L'accès d'origine** (`original: true`, un au plus, à clé saisie, jamais le consentement d'une personne ; proposé le 2027-01-02) : celui qu'avait le connecteur avant d'en déclarer plusieurs. Un compte connecté alors ne retient aucun nom ; il s'ouvre par cet accès, sans être réécrit, et la version d'avant le lit encore. Un compte neuf nomme toujours son accès. Sans marque, un compte sans nom reste refusé, comme un compte qui nomme un accès que la description ne porte plus. Dans un connecteur, la marque ne change pas d'accès et ne se retire pas sans version majeure (`python -m fabrique.commits`) ; la poser la première fois est permis.
- **La sortie TypeScript** porte `accesses` à la place de `auth`, `credential` et `modes` (`ConnectorAccess`, `Access`, `ts/src/types.ts`) : un hôte qui lit `connector.auth` sans regarder `accesses` ne compile plus, plutôt que de lire un connecteur à moitié.

### Le compte de service

`oauth2_jwt_bearer` : l'hôte signe une assertion avec la clé privée du compte et l'échange contre un jeton d'accès, posé ensuite en `Authorization: Bearer`, sans consentement ni renouvellement (une nouvelle assertion à l'échéance).

- **La description** : `token_url`, une adresse `https` fixe (ni gabarit, ni query, ni `token_urls`), qui est aussi l'audience de l'assertion ; `scopes`, une liste non vide, joints par des espaces dans l'assertion ; `key`, le seul champ de `credential`, secret (règle 2 de la [fabrique](fabrique.md)), qui porte le fichier JSON entier de la clé, collé tel que le fournisseur le donne. Pas de `sub`.
- **Les niveaux d'accès** (décidé le 2026-11-13) : à la place de `scopes`, `access_levels` (au moins `full` et un niveau restreint), `scope_implies` et `default_level`, comme pour un consentement ([niveaux d'accès](niveaux-d-acces.md)) ; chaque fonction déclare alors ses `scopes`. Le `scope` de l'assertion est celui du niveau du compte : celui que l'hôte a réglé pour l'organisation ou l'équipe, sinon `default_level`, sinon `full` ; un niveau non déclaré lève, jamais un repli. Aucun consentement : le compte de service ne consent à rien, le niveau décide seulement de ce que demande l'assertion ; passer de `read` à `full` ne demande rien à personne, la prochaine assertion porte les droits du nouveau niveau (le jeton gardé est indexé par ses droits). Les droits effectifs restent ceux que le fournisseur accorde au compte (un utilisateur Restricted de Search Console ne soumet pas de sitemap, même au niveau `full`) : le niveau borne, il n'accorde pas.
- **La clé** : l'hôte la lit et la refuse, avant tout envoi et dans cet ordre, quand elle n'est pas un objet JSON (`service_account_key_not_json`), quand `client_email` ou `private_key` manque ou est vide (`service_account_key_incomplete`), quand elle porte un `token_uri` autre que `token_url` (`service_account_key_foreign_token_uri` : la clé est un texte saisi, elle ne choisit pas où part une assertion signée), quand `private_key` n'est pas une clé RSA en PEM PKCS#8, étiquette `PRIVATE KEY` (`service_account_key_unreadable`). `private_key_id`, facultatif, devient le `kid` de l'en-tête ; les autres champs sont ignorés.
- **L'assertion** : en-tête `{ alg: RS256, typ: JWT }`, et `kid` quand la clé a un `private_key_id` ; revendications `{ iss: client_email, scope, aud: token_url, iat: maintenant, exp: iat + 3600 }`, en secondes. Chaque partie est sérialisée en JSON compact, dans cet ordre des clés, UTF-8, puis en base64url sans remplissage ; la signature RSASSA-PKCS1-v1_5 SHA-256 de `en-tête.revendications`, déterministe, est ajoutée de même. L'ordre et la sérialisation ne changent rien pour le fournisseur ; ils rendent l'assertion exacte, donc comparable d'un langage à l'autre.
- **La requête de jeton** : un seul `POST` à `token_url`, corps en formulaire `grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer&assertion=…`, jamais l'assertion en query, aucune redirection suivie. La réponse donne `access_token` et `expires_in`. Un refus `invalid_grant` marque le compte `credential_rejected` (la clé est révoquée, supprimée, ou le compte désactivé) ; tout autre refus, une redirection comprise, est une erreur du tiers (`upstream_error`) qui ne marque pas le compte.

Les cas communs `connectors/_cases/jwt_bearer.yaml` disent, pour une clé RSA de test jetable et une horloge, l'assertion exacte, la requête de jeton exacte, ce que donne la réponse, et le refus de chaque clé refusée. La clé de test n'y est jamais écrite en PEM, ni l'assertion entière : les gardes de secrets d'un dépôt public, celle d'oto-core comprise, qui copie la sortie TypeScript, refusent un en-tête de clé privée et un JWT en clair ; chaque côté encadre la clé à l'exécution.

### Compte de l'hôte et compte rattaché

Un champ de `credential` porte `holder` : `account` (par défaut : saisi avec le compte) ou `host` (fourni par l'application hôte, une fois pour toutes ses organisations ; jamais stocké avec le compte, montré ni saisissable). Un compte rattaché chez un tiers qui héberge les comptes de ses utilisateurs déclare `account_identity` : `{ name: account_id, label: LinkedIn account, pattern: "^[A-Za-z0-9_-]{1,64}$" }`, l'identifiant du compte chez le tiers, une valeur par compte, à motif ancré. Il ne se cite que dans `base_url`, ou dans chaque adresse de `base_urls`, après l'hôte (jamais à la place du schéma ou de l'hôte), et dans aucune autre adresse ; aucun argument, paramètre de chemin, de requête, de corps ou d'en-tête, ni aucune constante ne porte son nom, ni aucun champ de `credential`, réglage ou valeur de `from_token` (règle 8 de la [fabrique](fabrique.md)) : l'agent ne le fournit jamais, il vient du compte que la règle de partage de l'hôte a désigné. Un connecteur dont tous les champs sont `holder: host` est valide : le compte n'a alors que son identité, ou rien (une clé de l'hôte pour toutes ses organisations). L'hôte assemble à l'appel son secret, les champs du compte et l'identité ; il écrit l'identité par un seul service qui la vérifie auprès du tiers, jamais par une saisie (la clé de l'hôte atteint tous les comptes de son abonnement).

```yaml
connector:
  name: linkedin_unipile
  base_url: https://api.unipile.com/v2/{account_id}
  auth: { kind: api_key, in: header, name: X-API-KEY, key: api_key }
  credential:
    - { name: api_key, label: Unipile API key, secret: true, holder: host }
  account_identity: { name: account_id, label: LinkedIn account, pattern: "^[A-Za-z0-9_-]{1,64}$" }
```

### Compte jamais partagé

Proposé le 2026-12-28, à valider par le mainteneur. `accounts_never_shared: true`, à côté de `modes` (au sommet du connecteur, même avec `accesses`), dit que chaque compte n'est qu'à la personne qui l'a connecté : l'hôte n'admet ni compte d'organisation ou d'équipe, ni règle de partage. `modes` dit qui possède un compte ; cette marque dit que son propriétaire ne le prête pas. Elle vaut `true` ou n'est pas écrite. Règle 35 de la [fabrique](fabrique.md), jugée pour chaque accès : jamais avec `byo_org`, et chaque accès s'ouvre par chacun pour soi (`byo_user`, ou `platform` avec `oauth2_user` ou `account_identity`).

Chaque fonction sensible d'un tel connecteur dit si elle envoie quelque chose à quelqu'un ; les envois d'un compte rattaché, partageable ou non, se plafonnent ([format](format-de-description.md), « Dire ce qui part »).

La sortie TypeScript la porte (`accountsNeverShared`) ; la sortie Python ne la porte pas, et rien n'y change : l'hôte Python partage un compte selon ses propres règles. Une définition Custom API ne l'admet pas.

### Contrôles

`tests/test_connector_descriptions.py` fait refuser, sur des variantes du fichier Sellsy : `client_auth` absent, `token_url` absent, `credential` absent, `token_url` et `token_urls` ensemble, `base_url` et `base_urls` ensemble, liste fermée d'une valeur, `text` sans motif ou à motif non ancré, `url` à liste, gabarit à `/` final, clé en query préfixée, clé sans place, `oauth2_user` avec un credential, avec `client_id`, sans identité, `rotates` hors `refresh_token`, `exchange` sans sa demande, paramètre d'autorisation réservé à l'hôte, PKCE inconnu ; pour l'identité à une adresse, sept de plus (sans droits ou à liste vide, avec aussi une fonction, hors `https`, avec une query, en gabarit, sans chemin) ; pour le compte de l'hôte et le compte rattaché, six de plus (`holder` inconnu, champ fourni par l'hôte dans un `oauth2_user`, identité à motif non ancré, sans motif, à nom invalide, à clé inconnue) ; pour `basic`, deux de plus (sans mot de passe, à identifiant vide) ; pour les niveaux d'accès, treize de plus (niveaux et `scopes` ensemble, sans `full`, `full` seul, niveau sans droits ou à liste vide, à clé inconnue ou à nom invalide, `scope_implies` sans niveaux ou à liste vide, niveaux hors `oauth2_user`, `scopes` d'une fonction sans niveaux, fonction sans `scopes` ou à liste vide dans un connecteur à niveaux). Les règles hors schéma sont les règles 2, 5, 6, 7 et 8 de la [fabrique](fabrique.md) ; pour le compte de service, onze de plus (sans `token_url`, sans `scopes` ou à liste vide, sans `key`, `token_url` en gabarit, à query, hors `https`, `token_urls`, niveaux d'accès, `sub`, sans `credential`). Les règles hors schéma sont aussi jugées par `tests/test_fabrique.py` (`key` qui ne nomme pas un champ, un second champ, un champ non secret, un en-tête `Authorization` constant). Les cas communs `connectors/_cases/auth.yaml` disent, sur des valeurs de champs, la requête signée ; `connectors/_cases/jwt_bearer.yaml`, l'échange du compte de service. Pour plusieurs accès, `tests/test_fabrique.py` fait refuser un nom d'accès en double, une règle d'un seul accès (règles 2 et 7), `auth` ou `modes` à côté de `accesses`, un seul accès, un credential en `oauth2_user`, un accès sans niveaux ou sans libellé ; `tests/test_engine_exchanges.py` joue les deux accès de `google_search_console` contre le moteur.

## Décisions et alternatives écartées

- **Un seul secret par compte, l'adresse ou la région dans un champ du credential** : écarté le 2026-10-08. Un compte garde tous ses champs ; une région ou une adresse est un réglage non secret, typé, cité par un gabarit, que l'écran de l'hôte propose et que l'exécution vérifie.
- **Un connecteur par région** (`typeform_eu`) : écarté le 2026-10-08 ; les fonctions et le contrat ne changent pas avec l'hôte.
- **`oauth2_user` renvoyé à du code écrit à la main, le jeton passé en `bearer`** : écarté le 2026-10-08. Le consentement (adresses, scopes, PKCE, renouvellement, rotation, identité) se décrit, et l'hôte l'exécute une fois pour tous.
- **L'identifiant et le secret du client OAuth dans `credential`** : écarté le 2026-10-08. Ils appartiennent à l'application, pas au compte d'une personne.
- **Deux jetons dans un même compte, choisis par fonction ou par argument** : écarté le 2026-10-22 (« Un compte, un accès »).
- **Deux connecteurs pour deux accès aux mêmes fonctions** (`google_search_console` par compte de service, un second connecteur par la connexion Google d'une personne) : écarté le 2026-11-19. Les fonctions, leurs descriptions, la table d'erreurs et les recettes des agents seraient écrites deux fois et divergeraient ; seul le compte change. Deux connecteurs restent la règle quand les fonctions diffèrent.
- **Des niveaux d'accès exigés dans chaque accès** : écarté le 2026-11-24. Les niveaux ne s'écrivent qu'en `oauth2_user` et `oauth2_jwt_bearer` : l'exigence fermait `accesses` à tout accès par clé. **Des niveaux dans certains accès seulement** : écarté le même jour ; une fonction déclare ses `scopes` pour tout le connecteur, et un accès sans niveaux n'aurait aucun droit auquel les comparer.
- **Un accès principal (`auth` au sommet) et des accès de plus à côté** : écarté le 2026-11-19. Un accès serait celui qu'on lit par défaut, et un hôte qui ignore les autres servirait un connecteur à moitié sans le savoir ; `accesses` remplace `auth`, et un hôte qui ne le lit pas échoue.
- **Une porte générique sur le corps des demandes de jeton (`token_params`)** : écarté le 2026-11-24 au profit de `resource`. Une notion standard se décrit par son nom et son sens précis, et l'hôte la pose d'un seul geste aux trois endroits ; une table libre de paramètres de jeton laisserait le connecteur la répéter à la main, à l'autorisation (`authorize_params`) et au jeton, avec le risque d'en oublier un.
- **Le compte de service en champs séparés (`client_email`, `private_key`) dans `credential`** : écarté le 2026-11-06. Le fournisseur donne un fichier ; le coller entier évite une recopie fautive (une clé PEM aux retours à la ligne perdus) et l'hôte le lit une fois.
- **L'adresse de jeton lue dans la clé (`token_uri`)** : écarté le 2026-11-06. Un texte saisi désignerait la destination d'une assertion signée ; `token_url` est fixé par la description, et une clé qui en dit un autre est refusée.
- **Le compte de service comme une variante d'`oauth2_client_credentials`** : écarté le 2026-11-06. Il n'a ni identifiant ni secret de client, et sa requête porte une assertion signée de la clé du compte ; un mode à part garde chaque branche du schéma fermée.

- **Lire l'identifiant à chaque appel, plutôt qu'à la saisie de la clé** : écarté le 2026-12-31. La clé partirait sans cesse vers un second hôte, et un compte pourrait changer de société sans que personne ne le voie.

## Sécurité et confidentialité

- Le fichier ne porte aucun secret : il nomme les champs du credential (`secret: true`) et `auth` y renvoie par leur nom ; un réglage n'est jamais un secret. Le secret est fourni par le consommateur à chaque appel ; la lib n'en lit aucun (garde `tests/test_no_secret_read_guard.py`).
- Une clé passée en query (`in: query`) est admise : le tiers l'a voulue là et la voit de toute façon ; l'exécution la masque dans tout journal, adresse comprise.
- Une adresse saisie par un admin (`url`, valeur de `from_token`) n'est suivie qu'en `https`, vers un hôte qui ne résout jamais vers une adresse interne, sans redirection ; le format le déclare, l'exécution le garde.
- `base_url` nomme la racine documentée de l'API de l'éditeur. Une coordonnée tirée du front d'un tiers (clé d'API publique, identifiant d'application) n'entre jamais dans un fichier (`docs/conventions.md`).
- L'identité d'un compte rattaché ne vient jamais de l'agent : la clé de l'hôte atteint tous les comptes de son abonnement.
- Compte de service : la clé privée ne quitte jamais l'hôte, seule l'assertion part, dans le corps (jamais en query, donc jamais dans une adresse journalisée), vers `token_url` seulement, sans redirection suivie ; un `token_uri` étranger fait refuser la clé (falsification de requête côté serveur). Un refus cite ce qu'a répondu le tiers (`error`, `error_description`), jamais la requête.

### Le jeton de rafraîchissement du compte

`oauth2_refresh_token` (décidé le 2026-12-14) : le compte apporte trois valeurs, l'identifiant et le secret de son client OAuth et un jeton de rafraîchissement émis pour ce client, et l'hôte n'en obtient que des jetons d'accès. C'est le mode d'une API dont l'éditeur fait créer le client et le jeton dans sa console (Zoho : « Self Client ») ; le client appartient au compte, pas à l'hôte, ce qui le distingue d'`oauth2_user`, et aucun consentement n'est mené.

```yaml
auth:
  kind: oauth2_refresh_token
  token_urls: { setting: data_center, values: { eu: https://accounts.zoho.eu/oauth/v2/token, com: https://accounts.zoho.com/oauth/v2/token } }
  token_request: form
  client_auth: body
  client_id: client_id
  client_secret: client_secret
  refresh_token: refresh_token
  prefix: "Zoho-oauthtoken "
```

- **La requête de jeton** : un seul `POST` à `token_url` (ou à l'adresse que `token_urls` donne au réglage du compte), `grant_type=refresh_token` et `refresh_token`, puis l'identifiant et le secret du client dans le corps (`client_auth: body`) ou en HTTP Basic (`basic`), le corps en formulaire ou en JSON (`token_request`) ; aucun `scope` (un renouvellement garde les droits du jeton émis), jamais une valeur en query, aucune redirection suivie.
- **Le jeton** : `access_token` et `expires_in` de la réponse (sinon `expires_in_default`) ; gardé en mémoire et indexé par l'empreinte du compte, comme un échange `client_credentials`, renouvelé une minute avant son échéance ou après un 401. Un jeton de rafraîchissement que la réponse renouvelle n'est pas relu : un éditeur qui fait tourner le jeton de rafraîchissement (« rotation ») ne se décrit pas par ce mode.
- **Les refus** : `invalid_grant` (le jeton de rafraîchissement est révoqué, expiré ou inconnu), `invalid_client` (le client est faux, ou d'une autre région de l'éditeur) et `invalid_code` (un code de refus de jeton supplémentaire, utilisé par un fournisseur pour un jeton de rafraîchissement mort) marquent le compte `credential_rejected` ; tout autre refus, une redirection comprise, est une erreur du tiers (`upstream_error`). Un éditeur qui refuse sous un 2xx, une `error` OAuth au corps et sans `access_token` (Zoho), se lit de même ; un 2xx sans jeton ni `error` reste une réponse illisible.
- **Les cas communs** `connectors/_cases/refresh_token.yaml` disent, sur des valeurs de champs et de réglages, la requête de jeton exacte, ce que donne la réponse (les en-têtes de l'appel, préfixe et en-tête du connecteur résolu compris, et l'échéance) et le refus de chaque réponse refusée.

### La connexion par session

`session_login` (2026-12-28) : pour un service qui n'a ni clé ni OAuth, seulement une page de connexion. L'hôte échange l'identifiant et le mot de passe d'un compte utilisateur contre un cookie, qu'il pose sur chaque appel. Une clé vaut mieux quand elle existe : ce mode porte un mot de passe de personne, d'où ses bornes, plus serrées que celles des autres.

```yaml
auth:
  kind: session_login
  login_path: /api/login
  login: login
  password: password
  session: { path: cookie, pattern: "^SID=[A-Za-z0-9,-]+$" }
  expires_in: { path: cookieDuration, default: 3600 }
  closed: { path: error, equals: [session_closed] }
  closed_page: window.location
  in: cookie
```

- **La connexion** : un seul `POST` JSON à `login_path`, un chemin fixe sous l'adresse résolue du connecteur (ni gabarit, ni query, ni segment `.` ou `..`), des deux champs, chacun sous son nom ; jamais rejoué, aucune redirection suivie, une réponse de 64 Ko au plus.
- **Le cookie** : lu à `session.path`, et refusé s'il ne correspond pas en entier à `session.pattern`, écrit `^NOM=[classe]+$`, `^NOM=[classe]{n}$` ou `^NOM=[classe]{n,m}$`, sans groupe, point ni barre inverse : ce sous-ensemble se lit pareil en JavaScript et en Python, et la valeur ne peut porter ni second cookie ni fin de ligne. Il ne part que sous l'adresse qui l'a donné. L'hôte de cette adresse est fixe : un réglage du compte ne se cite qu'après lui.
- **La durée** : `expires_in.path`, un entier de secondes ou son texte (`3600`, `3600s`), sinon `expires_in.default`, 3600 sans lui ; toujours tenue de 300 à 3600 secondes.
- **La session fermée** : un 401, une page `text/html` là où `output.file` attend un document, ou la condition `closed` (celle de la [table d'erreurs](signal-de-refus.md)) sur une réponse JSON 2xx. L'hôte rouvre une session et rejoue la lecture, une fois, jamais pour une session de moins d'une minute ; une écriture n'est jamais rejouée.
- **La page d'une session fermée** : `closed_page`, facultatif, un texte fixe de 3 à 80 caractères ASCII visibles, pour un service qui annonce aussi en `text/html` ses vrais textes. Déclaré, une réponse 2xx `text/html` à une fonction qui rend un document ne vaut session fermée que si ce texte est, entier, dans ses 300 premiers octets ; sinon elle suit le chemin de tout document (nom, type, borne). Sans lui, toute page HTML vaut session fermée. L'hôte regarde ce début sans perdre ni relire le corps ; un corps coupé garde son erreur. Un vrai texte qui porte ce mot dans son début coûte une connexion, puis se dit illisible.
- **Le refus** : seul un 401 de la connexion dit le mot de passe faux et marque le compte `credential_rejected` ; plus aucune connexion ne part alors avant une nouvelle saisie, pour ne pas bloquer l'utilisateur chez le service. Tout autre échec laisse le mot de passe hors de cause. Après un échec autre qu'un 401, les connexions du compte font une pause : une minute, doublée à chaque échec qui suit, une heure au plus. D'où les interdits de la règle 37 de la [fabrique](fabrique.md) : ni `marks_account`, ni `probe.balance`, ni `account_identity`, ni `output.file` en `auth: account`.
- **Réservée aux connecteurs partagés** : une définition [Custom API](custom-api.md) qui la déclare est refusée.
- **Ce qui ne se dit nulle part** : ni l'identifiant (souvent une adresse mail), ni le mot de passe, ni le cookie, ni la réponse de connexion n'entrent dans une adresse, une erreur ou un journal.
- **Les cas communs** `connectors/_cases/session_login.json` disent les motifs admis, les cookies acceptés, les durées gardées, les textes de `closed_page` et les pages qui disent la session fermée.

## Écart avec le code

- `session_login` (2026-12-28) est écrit dans le schéma, la fabrique (règle 37), la sortie TypeScript et son contrat (`ts/src/types.ts`), les cas communs et le moteur Python (`oto/connectors/engine/session_login.py`), qui n'exécute pas `output.file` : une page HTML à la place d'un document, `closed_page` compris, ne s'y lit donc pas. Un paquet d'oto-core qui ne connaît pas ce mode, ou `closed_page`, le refuse à la déclaration.
- Le moteur Python garde la session et le refus d'un mot de passe dans la mémoire du processus, par empreinte du credential : un mot de passe changé repart, le même ressaisi à l'identique reste refusé jusqu'au redémarrage, quand oto-core lève la marque à la saisie ; un hôte à plusieurs processus se connecte une fois par processus.

- Oto-core exécute les réglages et leurs gabarits, `baseUrls`, `tokenUrls` en `oauth2_client_credentials`, la clé en en-tête ou en query, `clientAuth`, le consentement `oauth2_user` (`state` à usage unique, PKCE S256, renouvellement par `refresh_token` ou `exchange`, identité par une fonction ou une adresse), `holder` et `account_identity`, `basic` sans `username` (relu à son commit d26f513). En `oauth2_user`, il refuse encore à la déclaration les réglages, `tokenUrls` et `fromToken` (relu à son commit d3500b4) : `salesforce`, qui cite un réglage et l'instance de la réponse de jeton, n'y est pas servi tant qu'il ne les exécute pas ; il contrôle les niveaux d'accès sans les appliquer (le consentement demande les droits du niveau `full`).
- `in: query`, `token_urls` et `exchange` ne servent à aucune description.
- `oauth2_refresh_token`, `prefix` et les en-têtes du connecteur qui citent un réglage (2026-12-14) sont écrits dans le schéma, la fabrique (règles 2 et 6), la sortie TypeScript et son contrat (`ts/src/types.ts`), le moteur Python et les cas communs (`refresh_token.yaml`) ; seule `zohoanalytics` s'en sert (2026-12-15 ; Zoho CRM et Desk suivront). Le profil Custom API les refuse (`custom_api_auth_not_supported`, `custom_api_key_not_allowed`). **Oto-core ne les exécute pas encore** : il refuse à la déclaration un mode inconnu (`oauth2_refresh_token`), mais il ignorerait `prefix` (il enverrait `Bearer`) et enverrait un en-tête du connecteur tel quel, son gabarit `{nom}` non résolu ; aucune description qui pose `prefix` ou un en-tête à gabarit ne doit entrer dans un paquet épinglé par oto-core tant qu'il ne les exécute ni ne les refuse.
- `resource` (2026-11-24) est écrit dans le schéma, la fabrique (règle 2), la sortie TypeScript et son contrat (`ts/src/types.ts`) ; `fod` 2.0.0 s'en sert dans son accès `oauth` (`https://data.oto.zone/api`). Oto-core le sert depuis oto-now/oto-core#165 (fusionnée le 25/11/2026 : autorisation, échange du code, renouvellement) ; `mento` s'en sert aussi. Le moteur Python ne fait ni consentement ni échange : il reçoit le jeton de l'hôte, `resource` ne le concerne pas. Les cas communs de l'authentification (`connectors/_cases/auth.yaml`) ne décrivent pas le consentement : aucun cas n'y montre les trois endroits.
- `accesses` (2026-11-19) est écrit dans le schéma, la fabrique (règle 25), la sortie TypeScript et son contrat, la carte du parc et le moteur Python (`access`, `oto/connectors/engine/accesses.py`) ; `google_search_console` 2.0.0 s'en sert le premier, avec des niveaux dans ses deux accès ; `fod` 2.0.0 (2026-11-24) est le premier à plusieurs accès sans niveaux : la clé de l'organisation (`bearer`) ou la connexion OAuth d'une personne à une seule portée (`read`), son identité lue par `account_get`. Le moteur Python exécute l'accès `oauth2_user` avec le jeton que l'hôte passe (`token`), sans consentement ni renouvellement, qui restent à l'hôte. Oto-core lit `accesses` depuis sa 1.9.0 (oto-now/oto-core#129 : déclaration, colonne `accounts.access`, consentement par accès, signature par l'accès du compte) ; la règle des niveaux dans tous les accès ou dans aucun y entre par oto-now/oto-core#164, en cours. Le backend d'oto 1 ne sert de `google_search_console` qu'un accès, le compte de service, par `accesses.view` (en cours).
- `oauth2_jwt_bearer` (2026-11-06) est écrit dans le schéma, la fabrique (règle 2), la sortie TypeScript et son contrat (`ts/src/types.ts`) et les cas communs ; `google_search_console` s'en sert, avec des niveaux d'accès depuis sa version 1.1.0 (2026-11-13 : schéma, règle 7, `defaultLevel` dans la sortie, cas `assertion_at_default_level` et `assertion_at_level_full`, moteur Python par `access_level`). Oto-core ne l'exécute pas encore : un paquet antérieur refuse à la déclaration un mode inconnu. Le client Python `google_analytics` mène le même échange, écrit à la main (`oto/tools/google_analytics/auth.py`) : il refuse en plus une clé dont le `type` n'est pas `service_account` (un identifiant de client OAuth collé par erreur), ce que le format n'exige pas.
- Les clients Python `typeform` et `amplitude` prennent leur région en paramètre ; `microsoft` garde son module de consentement écrit à la main (`oto/tools/microsoft/auth.py`), que la description recopie ; la lib ne connaît pas les niveaux.
- `jefacture` : le renouvellement passe par une adresse propre (`/oauth2/refresh`) que le client appelle, alors que le format renouvelle à `token_url`.

## Questions ouvertes

- `session_login` : un service dont le refus de connexion n'est pas un 401, ou dont le cookie ne vient que de `Set-Cookie`, ne se décrit pas.
- Ce que le format ne sait pas encore dire : une signature par requête (`boondmanager`) ; en `oauth2_client_credentials`, l'authentification du client par certificat (assertion signée), que Microsoft recommande en production (`microsoft_app`), qui reposerait sur la signature de `oauth2_jwt_bearer` mais dans un autre flux (l'assertion authentifie le client d'un échange `client_credentials`, elle n'est pas la demande de jeton) : une suite possible ; un réglage cité ailleurs que dans une adresse ou un en-tête du connecteur (dans une query constante, un corps) ; l'identité lue dans la réponse de jeton plutôt que par une fonction ; un paramètre d'application autre que le client (`config_id`) ; des scopes séparés par des virgules ; le renouvellement à une adresse distincte de `token_url` (`jefacture`).
- `threecx` : une connexion par identifiant et mot de passe d'un compte utilisateur, un corps JSON dont la réponse porte le jeton à un chemin (`Token.access_token`) et dont un refus se lit dans le corps (`Status`), que ni `basic` ni `oauth2_client_credentials` ne disent ; une adresse saisie (réglage `url`) qui doit être une racine, sans chemin : le client la refuse, le réglage l'admet.
- `slack` : l'authentification du compte vers un autre hôte que `base_url` (les fichiers privés, sur `files.slack.com`) ; un client qui est le code de deux connecteurs, que `connectors/clients.yaml` rattache à un seul (un changement d'`oto.tools.slack` ne fait monter que la version de `slack`).
- Google : un connecteur par service ou un seul connecteur `google`, un consentement pour tous les services.
- Compte de service, hors périmètre du mode : la délégation à l'échelle du domaine (`sub`, le compte agit au nom d'une personne de l'organisation).

## Historique

- 2026-09-30 : le champ de `auth` qui nomme le secret (`key`, `token`, `username`, `password`), `scope` en OAuth2 — choix du projet (source : lot 2 du 30/09).
- 2026-10-08 : un compte garde tous les champs de son credential et des réglages non secrets (liste fermée, motif, adresse libre gardée à l'exécution) ; `base_url` et `token_url` dépendent d'un réglage (`base_urls`, `token_urls` ou gabarit) ; clé admise en query, masquée à l'exécution ; `client_auth` ; `oauth2_user` déclaratif, sans credential, l'application OAuth hors du compte — décidé par le mainteneur.
- 2026-10-16 : `scopes` d'une fonction et niveaux d'accès en `oauth2_user` ([niveaux d'accès](niveaux-d-acces.md)) ; l'identité d'un `oauth2_user` peut se lire à une adresse complète (`identity: { url, path, scopes }`), ses droits demandés à chaque niveau — décidé par le mainteneur.
- 2026-10-16 : champ fourni par l'hôte (`holder: host`) et identité d'un compte rattaché (`account_identity`), pour les messageries hébergées — décidé par le mainteneur (source : revue des connecteurs d'oto 2 du 16/10).
- 2026-10-17 : `holder` et `account_identity` (citée par l'adresse de base seulement, après l'hôte) écrits dans le schéma, la fabrique (règle 8) et la sortie TypeScript ; premier compte rattaché — choix du projet (source : décision du mainteneur du 16/10).
- 2026-10-21 : `auth.kind: basic` admet un `username` absent, l'identifiant vide (une clé seule en mot de passe) ; cas communs de l'authentification — décidé par le superviseur.
- 2026-10-22 : un accès propre, un connecteur : deux jetons d'un même service font deux connecteurs, sans changer le format — décidé par le mainteneur.
- 2026-11-03 : sorti de la note « Format de description » lors de son redécoupage en documents par sujet ; les résumés par connecteur sortent pour la carte du parc et l'en-tête de chaque description — décidé par le responsable produit (source : demande de rationalisation des connecteurs).
- 2026-11-06 : septième mode, `oauth2_jwt_bearer`, le compte de service (RFC 7523) : un seul champ secret, le fichier JSON de la clé ; `token_url` fixe, `token_uri` étranger refusé ; assertion RS256 exacte et requête de jeton en formulaire ; cas communs `connectors/_cases/jwt_bearer.yaml` ; `sub` et l'assertion client par certificat hors périmètre — décidé par le mainteneur (source : lecture de Search Console par un agent).
- 2026-11-13 : le compte de service reçoit des niveaux d'accès (`access_levels`, `scope_implies`) et un niveau par défaut (`default_level`), plutôt qu'un second connecteur ; le `scope` de l'assertion est celui du niveau du compte, sans consentement — décidé par le mainteneur (source : envoi d'un sitemap à Search Console).
- 2026-11-19 : plusieurs accès à un même connecteur (`accesses`), quand ils servent les mêmes fonctions ; « Un accès propre, un connecteur » devient « Un compte, un accès » ; `google_search_console` 2.0.0, compte de service ou connexion Google d'une personne — décidé par le mainteneur (source : oto-now/connectors#244, lot 2, réunir le `search_console` d'oto 1 et `google_search_console`).
- 2026-11-22 : `host_delegated`, le jeton de l'hôte qui exécute, sans credential, réservé au [profil hôte](profil-hote.md) — décidé par Alexis (source : la conception des fonctions d'un hôte, dans oto-core).
- 2026-11-24 : plusieurs accès, les niveaux d'accès dans tous les accès ou dans aucun ; sans niveaux, chaque accès ouvre tout le connecteur, un `oauth2_user` garde `scopes` et les fonctions n'en déclarent pas — décidé par le mainteneur (source : un service qui s'ouvre par une clé d'organisation ou par la connexion OAuth d'une personne, à une seule portée).
- 2026-11-24 : `oauth2_user` reçoit `resource`, l'indicateur de ressource (RFC 8707), un seul, posé par l'hôte à l'autorisation, à l'échange du code et à chaque renouvellement ; jamais dans `authorize_params` ; la porte générique `token_params` écartée — décidé par le mainteneur (source : un émetteur OIDC qui rend un jeton opaque quand la demande de jeton ne porte pas `resource`, essai réel).
- 2026-12-14 : neuvième mode, `oauth2_refresh_token`, le jeton de rafraîchissement que tient le compte avec son propre client (Self Client de Zoho) ; `prefix` facultatif du jeton dans `Authorization` pour les modes OAuth, `Bearer ` par défaut ; un en-tête du connecteur peut citer un réglage `choice` ou `text` du compte (ferme « un réglage cité ailleurs que dans une adresse » pour les en-têtes) ; cas communs `connectors/_cases/refresh_token.yaml` — décidé par le superviseur (source : décrire Zoho Analytics, CRM et Desk, servis par oto 1 en clients écrits à la main).
- 2026-12-15 : `invalid_code`, un code de refus de jeton supplémentaire utilisé par un fournisseur pour un jeton de rafraîchissement mort, marque aussi le compte `credential_rejected` en `oauth2_refresh_token` ; cas commun `refused_invalid_code_under_a_success` — décidé par le superviseur.
- 2026-12-27 : `oauth2_user` reçoit `revoke`, la révocation de l'autorisation chez le fournisseur (RFC 7009), et `identity.subject`, l'identifiant stable de la personne, exigé avec elle ; refusés aux définitions Custom API ; déclarés pour `google_calendar` et `google_sheets` — choix du projet (source : l'exécution de la révocation dans oto-core).
- 2026-12-28 : `accounts_never_shared`, des comptes jamais partagés (règle 35) ; sortie TypeScript seule — proposé, à valider par le mainteneur.
- 2026-12-28 : dixième mode, `session_login`, un identifiant et un mot de passe échangés contre un cookie de session, pour un service sans clé ; réservé aux connecteurs partagés, un refus de connexion marque le compte et arrête tout essai ; cas communs `connectors/_cases/session_login.json`, partagés avec oto-core — conception acceptée après relecture de sécurité (source : un service documentaire sans clé d'API).
- 2026-12-28 : `closed_page`, le texte qui dit la page d'une session fermée dans les 300 premiers octets d'une réponse HTML — demandé à la relecture de `session_login`.
- 2026-12-28 : `google_drive_files` 1.0.0, les seuls fichiers que la personne ouvre à l'application (`drive.file`), à côté de `google_drive` et de ses deux niveaux : un droit sans variante en lecture seule, qui sert moins de fonctions, fait un second connecteur ; un essai compare leurs fonctions communes — décidé par le responsable des connecteurs.
- 2026-12-31 : `host` sur un réglage `url`, `identity.url` et `revoke.url` en tête de ce réglage, `identity.organization` et la règle 41, pour l'adresse de connexion d'un `oauth2_user` ; `salesforce` 1.2.0 s'en sert (ferme « une adresse d'identité qui suive l'hôte du compte ») ; refusés aux définitions Custom API — conception acceptée après relecture de sécurité.
- 2026-12-31 : `read_from` sur un réglage `text`, lu auprès du service quand la clé est saisie (« Un réglage lu avec la clé », règle 43) ; `payfit` 2.0.0 s'en sert ; porté sans être exécuté par le moteur Python — proposé, à valider par le mainteneur.
- 2027-01-01 : `gmail` 2.6.0 et `google_drive` 1.5.0 déclarent `identity.subject` et `revoke`, comme `google_calendar` et `google_sheets`, et demandent `openid` et `email` : un compte branché avant se reconnecte — décidé par le responsable des connecteurs Google.
- 2027-01-02 : un fournisseur à régions (`authorize_urls`, `identity.urls`, `revoke.urls`, l'organisation par une seconde lecture), `identity.query`, `organization_header` et `scope_separator` ; `zohocrm_user` et `zohodesk_user` 1.0.0 s'en servent ; refusés aux définitions Custom API — proposé, à valider par le mainteneur.
- 2027-01-02 : `original`, l'accès à clé d'un compte qui n'en retient aucun, qui ne bouge pas sans version majeure ; ce que le fournisseur veut recevoir d'un consentement (`token_request`, `token_headers`, `no_scopes`, `granted_scopes_path`, `identity.introspect`, `identity.workspace`, `identity.requires`, `identity.subject` en liste, `request`, `headers` et `token_type_hint` de `revoke`), règle 44 ; cas communs `connectors/_cases/consent.yaml` ; refusés aux définitions Custom API — proposé, à valider par le mainteneur (source : Linear, HubSpot et Notion ouverts par chaque personne).
