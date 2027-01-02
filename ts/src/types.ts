// Le contrat des définitions que la fabrique génère depuis `connectors/*/connector.yaml` (écrit à la main, pas généré).
// Des données structurelles seulement : l'hôte adapte chaque définition à son propre contrat de fonction et exécute la
// requête avec son client HTTP, son coffre et son journal. Rien ici n'envoie de requête ni ne lit de secret.
import type { PathSlashes } from "./path-segment"

/** read : lecture ; write : écriture ; sensitive : envoie, supprime ou paie, confirmé avant exécution. */
export type FunctionClass = "read" | "write" | "sensitive"

export type HttpMethod = "GET" | "POST" | "PUT" | "PATCH" | "DELETE"

/** Un JSON Schema (2020-12), porté tel quel : l'hôte le valide avec un validateur JSON Schema standard. */
export type JsonSchema = { readonly [key: string]: unknown }

/** Valeur JSON, telle qu'une constante la porte. */
export type JsonValue = string | number | boolean | null | readonly JsonValue[] | { readonly [key: string]: JsonValue }

/**
 * Qui fournit un champ du credential. `account` : saisi avec le compte, gardé avec lui. `host` : fourni par l'application
 * hôte, une fois pour toutes ses organisations ; jamais stocké avec le compte, montré ni saisissable.
 */
export type CredentialHolder = "account" | "host"

/**
 * Un champ du credential que l'hôte fournit à l'appel ; un compte garde tous les champs que déclare son connecteur dont
 * `holder` est `account`, l'hôte ajoute les siens.
 */
export type CredentialField = {
  readonly name: string
  readonly label: string
  readonly secret: boolean
  readonly holder: CredentialHolder
}

/**
 * L'identité d'un compte rattaché chez un tiers qui héberge les comptes de ses utilisateurs (une messagerie hébergée) :
 * l'identifiant du compte chez le tiers, une valeur par compte, qui satisfait `pattern` (expression ancrée). Elle n'est
 * citée que par `baseUrl` (ou chaque adresse de `baseUrls`), après l'hôte, sous `{name}` ; aucun argument ni aucun
 * paramètre de requête ne la porte : l'agent ne la fournit jamais. L'hôte l'écrit par un seul service qui la vérifie
 * auprès du tiers, jamais par une saisie, et l'assemble à l'appel avec son secret et les champs du compte.
 */
export type AccountIdentity = { readonly name: string; readonly label: string; readonly pattern: string }

/**
 * Un réglage non secret d'un compte, saisi par qui le connecte. `choice` : une valeur d'une liste fermée (une région),
 * `default` à défaut. `text` : un texte libre qui satisfait `pattern` (le sous-domaine d'un tenant). `url` : une adresse
 * `https://` libre, saisie par un admin. Un réglage n'est cité que par une adresse (`baseUrl`, `baseUrls`, `tokenUrl`,
 * `tokenUrls`, `authorizeUrl`).
 *
 * L'hôte garde l'exécution : une adresse libre (réglage `url` ou valeur de `fromToken` en tête d'un gabarit) est en
 * `https` seulement, son hôte ne résout jamais vers une adresse interne (boucle locale, plages privées, lien-local), à
 * chaque résolution, et aucune redirection n'est suivie ; un réglage `text` ou `choice` ne se substitue que s'il ne
 * porte que des lettres, des chiffres, `-` et `_`. `host`, sur un réglage `url` : l'expression ancrée que l'hôte entier
 * satisfait ; la valeur n'est alors que `https://` et cet hôte, en ASCII minuscule, sans identifiants, port, chemin, query
 * ni fragment. L'hôte DOIT la contrôler à la saisie et à chaque lecture (`setting-host-cases.ts`).
 *
 * `readFrom`, sur un réglage `text` : personne ne le saisit, l'hôte le lit auprès du service quand la clé est saisie
 * (`SettingRead`). Un hôte qui ne fait pas cette lecture DOIT refuser la déclaration, jamais faire saisir la valeur.
 */
export type Setting =
  | { readonly name: string; readonly label: string; readonly type: "choice"; readonly choices: readonly string[]; readonly default?: string }
  | { readonly name: string; readonly label: string; readonly type: "text"; readonly pattern: string; readonly readFrom?: SettingRead }
  | { readonly name: string; readonly label: string; readonly type: "url"; readonly host?: string }

/**
 * Où lire un réglage avec la clé. L'hôte envoie une seule requête, à l'adresse fixe `url`, sans suivre de redirection : la clé
 * dans l'en-tête que dit `auth`, et dans le corps JSON les champs du credential que nomme `body` (nom côté API → champ).
 * `require` : chemin → valeur exacte, sans quoi la clé est refusée. `path` : la valeur, un texte ou un entier sûr écrit en
 * texte, contrôlée comme une saisie. Un échec refuse la clé et rien n'est gardé ; une clé qui donne une autre valeur que
 * celle du compte est refusée. Ni la clé ni la réponse ne vont dans un refus ou un journal (`setting-read-cases.ts`).
 */
export type SettingRead = {
  readonly method: "GET" | "POST"
  readonly url: string
  readonly body?: { readonly [apiName: string]: string }
  readonly require?: { readonly [path: string]: string | boolean }
  readonly path: string
}

/** Une adresse par valeur d'un réglage `choice` : chaque valeur a la sienne. */
export type UrlsBySetting = { readonly setting: string; readonly values: { readonly [choice: string]: string } }

/**
 * Comment l'identifiant et le secret du client atteignent le point de jeton : dans le corps de la requête, ou en HTTP
 * Basic.
 */
export type ClientAuth = "body" | "basic"

/** Le point de jeton : une adresse (gabarit possible sur les réglages) ou une adresse par valeur d'une liste fermée. */
export type TokenEndpoint = { readonly tokenUrl: string; readonly tokenUrls?: never } | { readonly tokenUrls: UrlsBySetting; readonly tokenUrl?: never }

/**
 * Le renouvellement d'un consentement. `refresh_token` : la demande par jeton de rafraîchissement ; si `rotates`, chaque
 * réponse porte un nouveau jeton de rafraîchissement qui remplace l'ancien, que l'hôte réécrit seulement si le jeton
 * stocké est encore celui qu'il a lu. `exchange` : le jeton d'accès courant, envoyé dans `exchange.tokenParam` avec
 * `grant_type` = `exchange.grantType`, contre un nouveau. `none` : le jeton vaut jusqu'à expiration ou révocation, puis
 * la personne consent de nouveau.
 */
export type OAuthRefresh =
  | { readonly refresh: "refresh_token"; readonly rotates: boolean; readonly exchange?: never }
  | { readonly refresh: "exchange"; readonly exchange: { readonly grantType: string; readonly tokenParam: string }; readonly rotates?: never }
  | { readonly refresh: "none"; readonly rotates?: never; readonly exchange?: never }

/** Les droits que demande le consentement d'un niveau d'accès, joints par des espaces. */
export type AccessLevel = { readonly scopes: readonly string[] }

/**
 * Les droits d'un consentement. Sans niveaux : `scopes`, qui est le niveau `full`. Avec niveaux : `accessLevels`, qui
 * porte `full` (il ne filtre rien) et au moins un niveau restreint (`read`, `support`…), et `scopeImplies`, un droit qui
 * en couvre d'autres, tel que le fournisseur le définit (jamais une règle devinée ; close : un droit impliqué n'en
 * implique pas d'autres que la clé ne liste pas). L'hôte choisit un niveau par organisation, puis par équipe, qui le
 * restreint sans jamais l'élargir ; `full` par défaut (un compte de service peut en nommer un autre, `defaultLevel`).
 * Une fonction est servie à un niveau quand chacun de ses `scopes` est un droit du niveau ou impliqué par l'un d'eux ; sinon elle sort de ce que voit l'agent et l'appel est refusé par
 * `access_level_denied`, qui nomme le niveau et l'opération. Le consentement demande les droits du niveau en vigueur au
 * départ, signé dans l'état du flux ; passer d'un niveau restreint à `full` demande un nouveau consentement.
 */
export type OAuthScopes =
  | { readonly scopes?: readonly string[]; readonly accessLevels?: never; readonly scopeImplies?: never }
  | {
      readonly accessLevels: { readonly full: AccessLevel; readonly [level: string]: AccessLevel }
      readonly scopeImplies?: { readonly [scope: string]: readonly string[] }
      readonly scopes?: never
    }

/**
 * Les droits d'un compte de service : `scopes` (le niveau `full`), ou des niveaux d'accès comme ceux d'un consentement
 * (`OAuthScopes`), dont `defaultLevel`, le niveau d'un compte sans réglage, qui doit être un niveau déclaré.
 */
export type ServiceAccountScopes =
  | { readonly scopes: readonly string[]; readonly accessLevels?: never; readonly scopeImplies?: never; readonly defaultLevel?: never }
  | {
      readonly accessLevels: { readonly full: AccessLevel; readonly [level: string]: AccessLevel }
      readonly scopeImplies?: { readonly [scope: string]: readonly string[] }
      readonly defaultLevel?: string
      readonly scopes?: never
    }

/**
 * L'adresse d'autorisation : une, ou une par région d'un fournisseur à régions. Alors le réglage `choice`, sans défaut, est le
 * seul du connecteur : l'hôte DOIT le faire choisir avec l'application OAuth, jamais avec le compte. Le secret, le code et le
 * jeton de rafraîchissement ne vont qu'à l'hôte de l'autorisation de cette région ; le jeton d'accès, aussi à l'identité et à
 * l'API. Une adresse rendue par le fournisseur n'est jamais suivie.
 */
export type AuthorizeEndpoint = { readonly authorizeUrl: string; readonly authorizeUrls?: never } | { readonly authorizeUrls: UrlsBySetting; readonly authorizeUrl?: never }

/**
 * L'organisation du fournisseur, lue en `GET` avec le jeton d'accès à sa propre adresse. `path` traverse les listes (`data.id` :
 * chaque élément) ; plusieurs organisations se refusent, sauf si `organizationHeader` nomme celle déjà gardée. `more` : le chemin
 * qui dit qu'une page suit ; la liste est alors partielle, et aucune organisation n'en est lue.
 */
export type OrganizationReading = { readonly urls: UrlsBySetting; readonly path: string; readonly more?: string }

/** Le chemin de l'identifiant stable de qui a consenti, ou plusieurs, dont les valeurs ensemble désignent un compte. */
export type IdentitySubject = string | readonly string[]

/** Une valeur constante que la réponse d'identité doit porter à ce chemin pointé : la sorte d'application attendue. */
export interface IdentityRequirement {
  readonly path: string
  readonly equals: string | number | boolean
}

/**
 * Le consentement d'une personne (code d'autorisation, OAuth 2.0). L'application OAuth (identifiant et secret du client)
 * n'est ni dans la description ni dans `credential` : c'est celle de l'hôte, ou celle que pose l'organisation. Les jetons
 * qu'il rend ne sont pas des champs de `credential`. Le point de jeton reçoit un corps en formulaire ; les `scopes` se
 * joignent par des espaces, ou par `scopeSeparator` ; `authorizeParams` s'ajoutent à l'adresse d'autorisation, jamais un paramètre que l'hôte
 * pose lui-même (`client_id`, `redirect_uri`, `response_type`, `scope`, `state`, `code_challenge*`) ni `resource`.
 */
export type OAuthUser = {
  readonly kind: "oauth2_user"
  /** Ce qui joint les droits à l'autorisation, quand le fournisseur ne prend pas l'espace de la RFC 6749 : une virgule. */
  readonly scopeSeparator?: ","
  /**
   * L'en-tête où chaque appel porte l'identifiant de l'organisation du fournisseur gardée avec l'application
   * (`identity.organization`). L'hôte DOIT le poser lui-même, et ne rien envoyer tant qu'aucune n'est gardée : ni l'agent ni
   * une fonction ne le donne.
   */
  readonly organizationHeader?: string
  readonly clientAuth: ClientAuth
  /** Le corps de chaque demande au point de jeton (code, renouvellement, échange) : un formulaire sans elle (RFC 6749). */
  readonly tokenRequest?: "json" | "form"
  /** Des en-têtes constants de chaque demande au point de jeton, que l'hôte DOIT poser tels quels (une version exigée). */
  readonly tokenHeaders?: { readonly [header: string]: string }
  /** Le fournisseur ne connaît aucun droit : rien n'est demandé. Ni `scopes`, ni `accessLevels` ne vont avec lui. */
  readonly noScopes?: true
  /** Le chemin, dans la réponse de jeton, de la liste des droits accordés, à la place du texte `scope`. */
  readonly grantedScopesPath?: string
  readonly authorizeParams?: { readonly [param: string]: string }
  /** Preuve de possession du code (PKCE), par SHA-256. */
  readonly pkce?: "S256"
  /**
   * L'indicateur de ressource de l'API chez le fournisseur (RFC 8707), un seul : une adresse https fixe, sans fragment.
   * Déclaré, l'hôte DOIT le poser, tel quel, en paramètre `resource` aux trois endroits : l'adresse d'autorisation, le
   * corps de l'échange du code, et le corps de chaque renouvellement (`refresh_token`, ou `exchange`). Un émetteur qui
   * ne le reçoit pas à la demande de jeton peut rendre un jeton sans la bonne audience. Jamais dans `authorizeParams`.
   */
  readonly resource?: string
  /** Durée de vie, en secondes, d'un jeton d'accès dont la réponse n'en donne pas. */
  readonly expiresInDefault?: number
  /**
   * Qui a consenti, lu juste après le consentement pour nommer le compte, et le chemin pointé d'une valeur non vide de
   * la réponse (l'adresse de la personne). Soit `function` (nom qualifié, une lecture sans argument requis), appelée avec
   * `{}` ; soit `url`, une adresse complète hors de `baseUrl` (le service d'identité commun d'un fournisseur), lue en
   * `GET` avec le jeton d'accès et sans argument, et `scopes`, les droits qu'elle exige, que le consentement demande à
   * chaque niveau. `subject` : le chemin pointé de l'identifiant que le fournisseur ne change jamais pour cette personne
   * (`sub`), exigé avec `revoke`. `url` est fixe, ou commence par le réglage `url` dont vient l'adresse de connexion ;
   * `organization`, toujours dit alors, est le chemin pointé de l'identifiant de l'organisation du fournisseur où la personne
   * a consenti : l'hôte DOIT garder le premier avec l'application, et refuser le compte d'une autre. Chez un fournisseur à
   * régions, `urls` donne l'adresse de chaque région, et `organization` peut être une seconde lecture (`OrganizationReading`).
   * `query` : des paramètres fixes, à envoyer tels quels à cette adresse, jamais à celle de l'organisation ; un hôte qui ne
   * les envoie pas DOIT refuser la description, car la réponse pourrait nommer une autre personne. `introspect` : l'adresse
   * fixe, à l'hôte de `tokenUrl`, qui dit à qui est un jeton (RFC 7662) ; l'hôte y envoie en formulaire `token`,
   * `token_type_hint` (`access_token`) et le client selon `clientAuth`, et DOIT refuser une réponse qui ne dit pas `active: true`.
   * `subject` en liste : ses valeurs, ensemble, désignent le compte. `workspace` : le chemin du nom de l'espace du fournisseur,
   * que l'hôte DOIT ajouter au nom du compte, pour que la même personne garde un compte par espace. `requires` : ce que la même
   * réponse doit dire, type compris ; l'hôte DOIT refuser la connexion, et ne rien ranger, si une valeur manque ou diffère.
   */
  readonly identity:
    | { readonly function: string; readonly path: string; readonly subject?: IdentitySubject; readonly workspace?: string; readonly requires?: readonly IdentityRequirement[]; readonly introspect?: never; readonly url?: never; readonly urls?: never; readonly scopes?: never }
    | { readonly introspect: string; readonly clientAuth: ClientAuth; readonly path: string; readonly subject?: IdentitySubject; readonly workspace?: string; readonly requires?: readonly IdentityRequirement[]; readonly function?: never; readonly url?: never; readonly urls?: never; readonly scopes?: never }
    | ({
        readonly path: string
        readonly scopes: readonly string[]
        readonly query?: { readonly [param: string]: string }
        readonly subject?: IdentitySubject
        readonly workspace?: string; readonly requires?: readonly IdentityRequirement[]
        readonly introspect?: never
        readonly function?: never
      } & (
        | { readonly url: string; readonly organization?: string; readonly urls?: never }
        | { readonly urls: UrlsBySetting; readonly organization: string | OrganizationReading; readonly url?: never }
      ))
  /**
   * Comment retirer l'autorisation chez le fournisseur : un `POST` du jeton (paramètre `token`), en formulaire, ou selon `request` et `headers`, comme au point de jeton, à une
   * adresse fixe, ou qui commence par le réglage dont vient l'adresse de connexion (RFC 7009). Un fournisseur peut retirer d'un coup tous les jetons que la même personne a donnés à la
   * même application : l'hôte DOIT savoir, par `identity.subject`, quels comptes la partagent. `manageUrl` : la page du
   * fournisseur où la personne retire elle-même cet accès. `tokenTypeHint` : la sorte du jeton part aussi (`token_type_hint`).
   */
  readonly revoke?: {
    readonly token: "refresh_token" | "access_token"
    readonly clientAuth: ClientAuth | "none"
    readonly request?: "json" | "form"
    readonly headers?: { readonly [header: string]: string }
    readonly tokenTypeHint?: true
    readonly manageUrl?: string
  } & ({ readonly url: string; readonly urls?: never } | { readonly urls: UrlsBySetting; readonly url?: never })
  /**
   * Champs de la réponse de jeton gardés avec le compte, non secrets, renouvelés à chaque réponse de jeton, cités par
   * `baseUrl` comme un réglage (une `instance_url` qui devient l'adresse de l'API). En tête de `baseUrl`, l'hôte DOIT la
   * comparer, à chaque réponse de jeton, à l'adresse de connexion : le même hôte entier, sinon rien n'est gardé ni envoyé.
   */
  readonly fromToken?: readonly string[]
  readonly prefix?: TokenPrefix
} & AuthorizeEndpoint & TokenEndpoint & OAuthRefresh & OAuthScopes

/**
 * Le texte posé avant le jeton d'accès dans `Authorization`, son espace final compris (`Zoho-oauthtoken `) ; absent,
 * `Bearer `. L'hôte DOIT le poser tel quel : un jeton envoyé en `Bearer` à une API qui nomme un autre schéma est refusé.
 */
export type TokenPrefix = string

/**
 * Un identifiant et un mot de passe échangés contre un cookie de session, pour un service sans clé ; pour un connecteur
 * partagé seulement, jamais une définition Custom API (règle 37). L'hôte envoie un seul `POST` JSON à `loginPath`, sous
 * l'adresse résolue du connecteur, des deux champs du compte `login` et `password`, chacun sous son nom, sans suivre de
 * redirection. `session` : où lire le cookie (`NOM=valeur`), et son motif, en correspondance entière ; `expiresIn` : où lire
 * sa durée (`3600`, `"3600s"`) et celle à défaut (3600 sans elle), toujours tenue de 300 à 3600 secondes ; `closed` : la
 * condition sur une réponse JSON 2xx qui dit la session fermée, en plus d'un 401 et d'une page HTML à la place d'un fichier ;
 * `closedPage` : le texte (3 à 80 caractères ASCII visibles) sans lequel une telle page n'est pas celle d'une session fermée,
 * cherché dans ses 300 premiers octets ; absent, toute page HTML l'est.
 * Le nom d'hôte de l'adresse est fixe : un réglage ne se cite qu'après lui. L'hôte DOIT ne poser le cookie que sous l'adresse
 * qui l'a donné ; n'ouvrir qu'une session et ne rejouer qu'une fois, jamais une écriture ; et, après un 401 de la connexion, ne plus rien envoyer tant que le mot de passe n'est pas ressaisi ;
 * après un autre échec, attendre une minute, doublée à chaque échec qui suit, une heure au plus.
 */
export type SessionLogin = {
  readonly kind: "session_login"
  readonly loginPath: string
  readonly login: string
  readonly password: string
  readonly session: { readonly path: string; readonly pattern: string }
  readonly expiresIn?: { readonly path?: string; readonly default?: number }
  readonly closed?: BodyCondition
  readonly closedPage?: string
  readonly in: "cookie"
}

/**
 * Chaque valeur qui désigne un secret nomme un champ de `credential`, jamais une valeur. Une clé passée en query
 * (`in: "query"`) est masquée par l'hôte dans tout journal, adresse comprise.
 */
export type Auth =
  | { readonly kind: "api_key"; readonly in: "header"; readonly name: string; readonly prefix?: string; readonly key: string }
  | { readonly kind: "api_key"; readonly in: "query"; readonly name: string; readonly prefix?: never; readonly key: string }
  | { readonly kind: "bearer"; readonly token: string }
  /**
   * `Authorization: Basic base64(username + ":" + password)`, le texte encodé en UTF-8. Sans `username`, l'identifiant est
   * vide : `Basic base64(":" + password)`, une clé seule passée en mot de passe. Cas communs : `./auth-cases`.
   */
  | { readonly kind: "basic"; readonly username?: string; readonly password: string }
  | ({
      readonly kind: "oauth2_client_credentials"
      readonly tokenRequest: "json" | "form"
      readonly clientAuth: ClientAuth
      readonly clientId: string
      readonly clientSecret: string
      readonly scope?: string
      readonly expiresInDefault?: number
      readonly prefix?: TokenPrefix
    } & TokenEndpoint)
  /**
   * Un jeton de rafraîchissement que tient le compte, émis pour le client OAuth du compte lui-même (un « self client ») :
   * `clientId`, `clientSecret` et `refreshToken` nomment trois champs de `credential`, `refreshToken` secret. L'hôte
   * l'échange au point de jeton (`grant_type=refresh_token`, `refresh_token`, l'identifiant et le secret du client selon
   * `clientAuth`, aucun `scope`) contre un jeton d'accès gardé jusqu'à son échéance, envoyé avec `prefix` (`Bearer ` par
   * défaut) ; aucun consentement. Un refus `invalid_grant`, `invalid_client` ou `invalid_code`, sous tout statut, un 2xx sans
   * `access_token` compris, marque le compte `credential_rejected` ; tout autre refus est une erreur du tiers.
   */
  | ({
      readonly kind: "oauth2_refresh_token"
      readonly tokenRequest: "json" | "form"
      readonly clientAuth: ClientAuth
      readonly clientId: string
      readonly clientSecret: string
      readonly refreshToken: string
      readonly expiresInDefault?: number
      readonly prefix?: TokenPrefix
    } & TokenEndpoint)
  | OAuthUser
  /**
   * Un compte de service (JWT bearer, RFC 7523). `key` nomme le seul champ de `credential`, secret : le fichier JSON entier
   * de la clé du compte de service, dont l'hôte exige `client_email` et `private_key` (PEM PKCS#8) ; `private_key_id`,
   * facultatif, devient le `kid` de l'en-tête ; une clé dont `token_uri` diffère de `tokenUrl` est refusée. L'hôte signe
   * en RS256 l'assertion `{ iss: client_email, scope: scopes joints par des espaces, aud: tokenUrl, iat, exp: iat + 3600 }`,
   * l'échange à `tokenUrl` (POST en formulaire, `grant_type=urn:ietf:params:oauth:grant-type:jwt-bearer`, `assertion`,
   * aucune redirection suivie) contre un jeton envoyé en `Authorization: Bearer`. Cas communs : `./jwt-bearer-cases`.
   * Les droits : `scopes`, ou des niveaux d'accès (`accessLevels`, `scopeImplies`, comme un consentement) ; le `scope` de
   * l'assertion est alors celui du niveau du compte, et `defaultLevel` nomme le niveau d'un compte dont l'organisation
   * ou l'équipe n'a choisi aucun (`full` sans lui). Aucun consentement : changer de niveau change seulement les droits de
   * la prochaine assertion (le jeton gardé est indexé par ses droits).
   */
  | ({ readonly kind: "oauth2_jwt_bearer"; readonly tokenUrl: string; readonly key: string; readonly prefix?: TokenPrefix } & ServiceAccountScopes)
  | SessionLogin
  /**
   * Le jeton vient de l'hôte qui exécute, jamais d'un compte (profil hôte seulement, règle 26 ; docs/conception/
   * profil-hote.md) : pour chaque appel, l'hôte obtient de `issuer` un jeton de la personne dont l'audience est `resource`,
   * l'API décrite, et l'envoie en `Authorization: Bearer`. Deux voies, sans repli silencieux de l'une à l'autre : l'échange
   * de jeton (RFC 8693) du jeton reçu, pour ses clients first-party ; le consentement de la personne (code d'autorisation
   * et jeton de rafraîchissement gardé par l'hôte), pour les clients third-party. Les points d'accès sont ceux que publie
   * l'émetteur ; le client de l'hôte est le sien, jamais dans la description. Aucun `credential`.
   */
  | { readonly kind: "host_delegated"; readonly issuer: string; readonly resource: string }
  | { readonly kind: "none" }

/**
 * Ce qu'un refus révèle du compte, pour que l'hôte le marque jusqu'à son prochain appel réussi : `credential_rejected`, le
 * service refuse la clé ou le jeton du compte ; `quota_exhausted`, ses crédits ou le quota de son offre sont épuisés.
 * Seul ce qui est déclaré marque : rien ne marque par défaut.
 */
export type AccountMark = "credential_rejected" | "quota_exhausted"

/**
 * Une condition sur le corps JSON de la réponse, sur la valeur au chemin pointé `path` (un indice de liste en chiffres),
 * par un seul opérateur. `equals` : la valeur est l'une des valeurs listées, de même type, exacte (`190` n'est pas `"190"`,
 * un texte garde sa casse). `contains` : la valeur est un texte qui contient l'un des textes listés, les deux mis en
 * minuscules par `toLowerCase()` (la casse Unicode par défaut, sans locale) ; une valeur absente, nulle, un nombre, un
 * booléen, une liste ou un objet ne contient rien, ni un corps qui n'est pas du JSON. L'entrée ne vaut que si la condition
 * tient ; sinon l'hôte essaie l'entrée suivante du même statut. Un statut 2xx n'est un refus que sous une condition (une
 * erreur GraphQL sous un 200). Cas communs : `./error-cases`.
 */
export type BodyCondition =
  | { readonly path: string; readonly equals: readonly (string | number | boolean)[]; readonly contains?: undefined }
  | { readonly path: string; readonly contains: readonly string[]; readonly equals?: undefined }

/**
 * Une ligne de la table d'erreurs du connecteur : un ou plusieurs statuts HTTP du tiers, une condition sur le corps
 * facultative, le refus nommé ; la première ligne qui s'applique l'emporte. `marksAccount` : le refus marque le compte
 * (jamais `credential_rejected` sur un 403, ni `quota_exhausted` sur un 429, sans condition sur le corps).
 */
export type ApiError = {
  readonly status: number | readonly number[]
  readonly code: string
  readonly message: string
  readonly retryable: boolean
  readonly body?: BodyCondition
  readonly marksAccount?: AccountMark
}

/**
 * La condition d'un refus de fonction sur le corps entier d'un document (`output.file`, `from: "body"`), sous un statut 2xx : le
 * corps, ses blancs ASCII de bord retirés, est ce texte, casse comprise (1 à 64 caractères ASCII). L'hôte refuse alors l'appel
 * et ne garde aucun fichier. Cas communs : `./session-login-cases`.
 */
export type WholeBody = { readonly text: string }

/**
 * Un refus propre à une fonction : surcharge ou complète la table d'erreurs ; `when` est un statut HTTP ou une condition.
 * `body` et `marksAccount` comme dans la table d'erreurs, sous un statut seulement ; `body` peut aussi porter sur le corps entier
 * d'un document.
 */
export type Refusal = {
  readonly code: string
  readonly when: number | string
  readonly message: string
  readonly body?: BodyCondition | WholeBody
  readonly marksAccount?: AccountMark
}

/** Un exemple d'arguments, valide contre le schéma de sa fonction (vérifié par la fabrique et par un test). */
export type Example = { readonly title: string; readonly input: { readonly [argument: string]: unknown } }

/** Nom côté API → nom de l'argument d'entrée. Chaque argument va à un seul endroit de la requête. */
export type ArgumentMap = { readonly [apiName: string]: string }

/**
 * Le corps en table : nom côté API → argument, ou → une table de même forme, emboîtée à toute profondeur (règle 22 de la
 * fabrique). L'hôte part de la constante du corps (`constants.body`) et pose chaque argument donné à son chemin, en
 * créant les objets parents qui manquent ; un argument absent ne part pas et ne crée rien. Un chemin n'est jamais à la
 * fois constant et argument : table et constante ne se rejoignent que par des objets.
 */
export type BodyMap = { readonly [apiName: string]: string | BodyMap }

/** En-tête → valeur constante ; jamais un secret. */
export type ConstantHeaders = { readonly [header: string]: string }

export type RequestSpec = {
  readonly method: HttpMethod
  /** Relatif à `baseUrl`, avec des `{param}` qui nomment des arguments, listés dans `pathParams`. */
  readonly path: string
  readonly pathParams: readonly string[]
  /**
   * Argument du chemin → ce que deviennent ses barres obliques (règle 33 de la fabrique) ; sans déclaration, une valeur qui
   * en porte une est refusée. L'hôte écrit chaque argument par `pathSegment` (`./path-segment`), qui prend cette valeur.
   */
  readonly pathSlashes?: { readonly [argument: string]: PathSlashes }
  /** Les listes s'y encodent selon `Connector.queryArrays`. */
  readonly query: ArgumentMap
  /**
   * Nom côté API → réglage du compte (`Connector.settings`), `choice` ou `text`, dont la valeur part en query à chaque
   * requête de la fonction, chaque page comprise, après les constantes et avant les arguments. Ce n'est pas un argument :
   * il n'est pas dans le schéma. Un réglage sans valeur refuse l'appel avant tout envoi (règle 39 de la fabrique).
   */
  readonly querySettings?: { readonly [apiName: string]: string }
  /**
   * Corps JSON, quelle que soit la méthode : un `DELETE` peut en porter un ; une table (`BodyMap`), emboîtée ou non ;
   * avec `files`, les parties texte du corps multipart, une table plate. Ou le nom d'un argument, un objet strict du schéma (`type: object`, `additionalProperties: false`, des
   * propriétés déclarées), requis, qui forme le corps entier : l'hôte envoie l'objet validé tel quel, en JSON, sans
   * constante de corps, sans fichier, sans pagination, jamais en `GET` (règle 20 de la fabrique).
   */
  readonly body: BodyMap | string
  /**
   * `true` : le corps construit (table, emboîtée ou non, constantes comprises, ou argument entier) part seul élément
   * d'une liste JSON, pour un tiers dont le corps est un tableau nu d'un objet. Exige un corps ; jamais en `GET` ni avec
   * `files` (règle 23 de la fabrique).
   */
  readonly bodyList?: true
  readonly headers: ArgumentMap
  /**
   * Nom de partie → argument qui porte l'identifiant d'un fichier en transit de l'appelant (un texte). Présent, le corps
   * part en `multipart/form-data` : chaque entrée de `body` et constante de corps devient une partie texte, chaque fichier
   * une partie au nom et au type du fichier. L'hôte lit le fichier sous l'identité de l'appelant, le consomme après un
   * envoi réussi, jamais après un refus ni un envoi ambigu. Seulement en `POST`, `PUT` ou `PATCH`, sans pagination.
   */
  readonly files?: ArgumentMap
  /**
   * `"related"` : le corps part en `multipart/related; boundary=<b>; type="application/json"` (RFC 2387), la frontière
   * tirée au hasard par l'hôte (128 bits au moins, 70 caractères au plus, retirée si elle paraît dans le contenu), sans
   * nom de partie : d'abord la table `body` et ses constantes en JSON (`application/json; charset=UTF-8`, `JSON.stringify`),
   * `{}` quand rien n'est donné, puis l'unique fichier de `files`, à son type, ses octets tels quels ; chaque ligne
   * d'en-tête et chaque délimiteur finit par CRLF, le délimiteur de fin aussi. Le reste est celui de `files` : fichier lu
   * sous l'identité de l'appelant, fichier en transit consommé après un envoi réussi seulement. Exige `files`, un seul
   * fichier, d'un argument requis (règle 30 de la fabrique). Absent : `multipart/form-data`.
   */
  readonly multipart?: "related"
  /**
   * Argument → la façon d'encoder ses fichiers dans le corps JSON (`InlineFile`). L'argument est placé au corps comme
   * tout argument, dans `body` (emboîté ou non) ou en corps entier ; seule sa valeur change : chaque identifiant devient
   * l'objet que bâtit `item`, une liste d'identifiants une liste d'objets, dans l'ordre. L'hôte lit chaque fichier sous
   * l'identité de l'appelant (un fichier en transit à lui, ou joint à une page qu'il lit ; un identifiant inconnu est
   * refusé comme inconnu), refuse l'appel avant tout envoi au-delà de `maxBytes` (`file_too_large`), consomme un fichier
   * en transit après un envoi réussi seulement, jamais un fichier de page, et n'écrit jamais le contenu dans un résultat
   * ni au journal. Jamais avec `files`, seulement en `POST`, `PUT` ou `PATCH`, sans pagination (règle 29 de la fabrique).
   */
  readonly inlineFiles?: { readonly [argument: string]: InlineFile }
  /**
   * Un message que l'hôte compose à partir d'arguments (`BuiltMessage`), encodé en base64url sans remplissage et posé
   * au corps JSON au chemin `at`, après les constantes et les arguments de `body`. Jamais avec un corps entier, `files`,
   * `inlineFiles` ni `bodyList`, seulement en `POST`, `PUT` ou `PATCH`, sans pagination (règle 31 de la fabrique).
   */
  readonly message?: BuiltMessage
  /**
   * Valeurs envoyées à chaque appel, sous leur nom côté API, en plus des arguments ; elles ne sont pas dans le schéma.
   * Un nom n'y est jamais aussi un nom d'argument de la même place ; au corps, la constante et la table (`BodyMap`) ne se
   * rejoignent que par des objets des deux côtés, à toute profondeur.
   */
  readonly constants?: {
    readonly query?: { readonly [apiName: string]: string | number | boolean }
    readonly body?: { readonly [apiName: string]: JsonValue }
    readonly headers?: ConstantHeaders
  }
  /** Argument → encodage appliqué avant de le placer : `json` sérialise l'argument structuré en une chaîne (`JSON.stringify`). */
  readonly encode?: { readonly [argument: string]: "json" }
}

/**
 * Un fichier encodé dans un corps JSON. `item` est le gabarit de l'objet que devient chaque fichier, sous les clés du
 * tiers (une clé en `@` admise) : chaque valeur est une constante, ou exactement l'un des marqueurs `"{name}"` (le nom du
 * fichier chez l'hôte), `"{type}"` (son type MIME) et `"{base64}"` (ses octets en base64 standard, RFC 4648 § 4, avec
 * remplissage, sans saut de ligne), ce dernier une fois et une seule ; jamais un marqueur dans un texte plus long.
 * `maxBytes` borne le total des octets décodés des fichiers de l'argument pour un appel, toujours dit (4 Mio par défaut,
 * 25 Mio au plus, tous arguments compris). `types` : les types MIME que le tiers prend ; un fichier d'un autre type refuse
 * l'appel (`file_type_refused`). `first` : l'objet placé avant ceux des fichiers, dans la même liste, pour un tiers qui y prend un texte
 * et des fichiers ; son gabarit porte une fois `"{value}"`, le texte de `argument`, requis, dont c'est la seule place.
 */
export type InlineFile = {
  readonly item: { readonly [key: string]: string | number | boolean }
  readonly types?: readonly string[]
  readonly first?: { readonly argument: string; readonly item: { readonly [key: string]: string | number | boolean } }
  readonly maxBytes: number
}

/**
 * Un message construit (RFC 5322, MIME, UTF-8 ; docs/conception/corps-de-requete.md, « Un message construit »). Chaque
 * champ nomme l'argument qui le donne ; un argument absent, ou une liste vide, n'écrit rien. Le message est une suite de
 * lignes, chacune finie par CRLF, la dernière aussi :
 * - les en-têtes, dans cet ordre : `To`, `Cc`, `Bcc` (adresses séparées par `,` CRLF espace), `Subject`, `In-Reply-To`,
 *   `References` (chaque jeton séparé par des espaces, joints par CRLF espace), `MIME-Version: 1.0`, puis le
 *   `Content-Type` de l'entité ; jamais `From` ni un autre en-tête. Une valeur qui porte un caractère de contrôle
 *   (U+0000 à U+001F, U+007F : CR et LF compris) refuse l'appel avant tout envoi (`message_header_control`). Une entrée
 *   d'adresse (espaces de bout retirés) est un seul destinataire : finie par `>` avec un `<`, son nom est le texte avant
 *   le dernier `<`, son addr-spec le texte jusqu'au `>` ; sinon l'entrée est l'addr-spec. Une addr-spec qui porte un
 *   blanc, `,`, `;`, `<`, `>` ou `"` refuse l'appel (`message_address`). Un nom hors de U+0020 à U+007E s'écrit en mots
 *   encodés (guillemets de bout retirés) ; un nom ASCII qui porte un caractère spécial de la RFC 5322 (§ 3.2.3) sans
 *   être déjà une chaîne citée s'écrit entre guillemets, `\` et `"` échappés ; puis ` <addr-spec>`. Un sujet qui n'est
 *   pas fait de U+0020 à U+007E est écrit en mots encodés : `=?UTF-8?B?<base64>?=`, chacun d'au plus 45 octets UTF-8 de
 *   caractères entiers, pris dans l'ordre, joints par CRLF espace ;
 * - le corps : `text/plain` (`text`), `text/html` (`html`), les deux en `multipart/alternative`, un `text/plain` vide
 *   sans l'un ni l'autre ; chaque partie `; charset=UTF-8`, `Content-Transfer-Encoding: base64`, lignes de 76 caractères ;
 * - avec des pièces jointes, un `multipart/mixed` : le corps, puis chaque fichier à son type, `Content-Disposition:
 *   attachment; filename="<nom>"` pour un nom de U+0020 à U+007E sans `"` ni `\`, sinon `filename*=UTF-8''<nom
 *   encodé en %XX hors attr-char>` (RFC 2231), coupé en `filename*0*`, `filename*1*`… par segments de 60 caractères au
 *   plus, chacun sur sa ligne ; ses octets en base64, lignes de 76 caractères ;
 * - chaque multipart : `Content-Type: multipart/<sorte>; boundary="<b>"`, une ligne vide, puis pour chaque partie `--<b>`,
 *   ses en-têtes, une ligne vide, son contenu, et enfin `--<b>--`. L'hôte tire chaque frontière au hasard (128 bits au
 *   moins, en lettres, chiffres, `-` et `_`, 70 caractères au plus), la plus extérieure d'abord, et la tire de nouveau
 *   si elle paraît dans le contenu ou dans une autre frontière.
 * `attachments` : les identifiants de fichiers de l'appelant, lus sous son identité ; un inconnu refuse l'appel
 * (`not_found`), un total d'octets décodés au-delà de `maxBytes` aussi (`file_too_large`), avant tout envoi ; un
 * fichier en transit est consommé après un envoi réussi seulement, jamais un fichier de page. `maxBytes` est dit avec
 * `attachments`, toujours (4 Mio par défaut, 25 Mio au plus).
 */
export type BuiltMessage = {
  readonly at: string
  readonly to?: string
  readonly cc?: string
  readonly bcc?: string
  readonly subject?: string
  readonly inReplyTo?: string
  readonly references?: string
  readonly text?: string
  readonly html?: string
  readonly attachments?: string
  readonly maxBytes?: number
  readonly forward?: ForwardedMessage
}

/** D'où vient l'argument d'une lecture d'un transfert : un argument requis de la fonction, une constante, un champ de la partie. */
export type ForwardSource = { readonly argument: string } | { readonly value: string | number | boolean } | { readonly part: string }

/**
 * Le message du compte que ce message transfère (docs/conception/corps-de-requete.md, « Transférer un message ») : `message`,
 * la lecture qui le rend en arbre de parties, à `mail` ; `files`, celle qui rend les octets d'une pièce, `max` au plus. L'hôte
 * les fait sur le compte de l'appel, avant de composer, tout ou rien ; `maxBytes` borne alors les textes et toutes les pièces
 * ensemble. Une fonction qui en déclare un écrit un brouillon et n'est servie qu'en TypeScript.
 */
export type ForwardedMessage = {
  readonly message: { readonly function: string; readonly arguments: { readonly [name: string]: ForwardSource }; readonly mail: string }
  readonly files: { readonly function: string; readonly arguments: { readonly [name: string]: ForwardSource }; readonly max: number }
}

/**
 * Présente, elle a ajouté au schéma les arguments `all_pages` et `max_pages`, qui ne vont pas dans la requête : l'hôte
 * suit `next` (chemin pointé dans la réponse) vers `requestParam` (un argument, placé en query ou au corps, emboîté ou non :
 * chaque page se compose comme la première, le curseur à la place de l'argument) tant que `all_pages` est vrai,
 * `max_pages` pages au plus.
 * Il s'arrête quand `next` est absent ou nul, ou quand `more` est présent et que la réponse y porte `false`.
 */
export type Pagination = {
  readonly kind: "cursor" | "page"
  readonly requestParam: string
  readonly next: string
  /** Chemin pointé d'un booléen de la réponse : `false` dit que la page est la dernière, quoi que porte `next`. */
  readonly more?: string
  readonly total?: string
  readonly maxPages: number
}

/**
 * Un fichier rendu par la fonction, toute sa sortie : l'hôte le lit, le range en fichier en transit de l'appelant (24 h,
 * la même durée pour tout fichier) et ne rend à l'agent que son identifiant, jamais les octets ni l'adresse du tiers.
 *
 * - `from` : où sont les octets. `body`, le corps de la réponse ; `url`, une adresse que porte la réponse JSON au chemin
 *   pointé `path`, téléchargée aussitôt (`https`, hôte public, sans identifiants, aucune redirection suivie) ; `base64`
 *   ou `base64url`, les octets encodés au chemin `path` de la réponse JSON, décodés strictement. La réponse JSON qui
 *   porte l'adresse ou l'encodage ne sort jamais, ni au résultat ni au journal. `json`, la réponse JSON elle-même (4 Mo
 *   au plus), ou sa branche au chemin pointé facultatif `path`, lu comme les autres chemins (un indice de liste en
 *   nombre), écrite en JSON (`JSON.stringify` de ce que lit `JSON.parse`), de type `application/json`, sans `types`, ni
 *   `auth`, nommée par son seul gabarit, qui finit par `.json` ; une branche absente, nulle, ou chaîne, liste ou objet
 *   vides refuse (`file_missing`), jamais un fichier vide. `text`, lue comme `json`, mais la branche est une chaîne,
 *   écrite telle quelle en UTF-8 (`TextEncoder`), sous des `types` de texte seulement (`text/*` ou `application/json`),
 *   nommée comme les autres sources (`name.header` excepté), sans contrôle du type annoncé ; absente, nulle ou vide, elle
 *   refuse (`file_missing`), toute autre valeur qu'une chaîne aussi (`file_unreadable`).
 * - `auth` (`from: "url"` seulement, toujours dit) : `none`, l'adresse reçoit une requête sans authentification ;
 *   `account`, celle du compte, seulement si l'adresse est à l'origine (schéma, hôte, port) de l'adresse de base
 *   résolue, sinon `file_foreign_origin` sans rien télécharger.
 * - `origin` (`auth: "account"` seulement) : l'unique origine qui reçoit cette authentification au téléchargement, à la
 *   place de celle de l'adresse de base : `https://` et un nom d'hôte exact. L'adresse commence par elle, suivie de `/`,
 *   sans barre oblique inverse ni caractère de contrôle, et s'analyse à cette même origine, sinon `file_foreign_origin`.
 * - `types` (absent avec `from: "json"`, toujours dit sinon) : extension → types MIME que le tiers peut annoncer, le premier étant celui du fichier rangé. Un type
 *   annoncé (`content-type` sans paramètres) qui n'est ni l'un de ceux de l'extension retenue, ni
 *   `application/octet-stream` ou `binary/octet-stream`, ni absent, refuse (`file_type_refused`).
 * - `name` : essayé dans cet ordre, `header` (`Content-Disposition` selon la RFC 6266, `filename*` avant `filename` ;
 *   celui du téléchargement pour `from: "url"`), `path` (un champ de la réponse JSON), puis `template` sur les arguments
 *   requis ; le premier nom dont l'extension est déclarée l'emporte, réduit à son dernier segment, sans caractère de
 *   contrôle, 255 caractères au plus, son extension lue en minuscules (`Facture.PDF` est un `pdf`, le nom gardé tel
 *   quel). Le gabarit finit par une extension déclarée, ou par l'argument `{file_name}` après un préfixe constant
 *   (requis, un texte, `maxLength` de 255 au plus), un nom que l'agent recopie d'une autre réponse, placé nulle part dans la requête : un nom dont
 *   l'extension n'est pas déclarée refuse (`file_extension_refused`).
 * - `maxBytes` : la borne, de 1 octet à 52 428 800 (50 Mo), ou à 4 194 304 (4 Mo) avec `from: "json"` ou `"text"`, toujours dite. Un `content-length` au-delà refuse avant toute
 *   lecture, sinon la lecture s'arrête au premier octet de trop (`file_too_large`) ; un fichier vide refuse
 *   (`file_missing`). Le délai de la fonction vaut de bout en bout, lecture du corps et téléchargement compris.
 * - `fallbackEncoding` (`from: "body"`, types `txt`, `csv` et `md` seulement) : l'encodage d'un corps qui n'est pas de l'UTF-8
 *   valide, converti en UTF-8 selon la table WHATWG avant d'être rangé, après les refus de la fonction ; le texte converti tient
 *   aussi sous `maxBytes`. De l'UTF-8 valide ne change pas ; un corps à octet nul ou à marque d'ordre UTF-16 non plus. Cas
 *   communs : `./text-encoding-cases`.
 *
 * Les refus communs aux deux côtés : `file_missing`, `file_download_refused`, `file_too_large`, `file_type_refused`,
 * `file_unreadable`, `file_foreign_origin`, `file_extension_refused` (`@otomata_tech/connectors/file-cases`), et ceux
 * de la déclaration (règle 17 de la fabrique) : `file_output_not_alone`, `file_auth_not_url`,
 * `file_origin_not_account`, `file_origin_malformed`, `file_within_source`, `file_json_types`,
 * `file_json_name`, `file_json_max_bytes`, `file_text_types`, `file_text_max_bytes`, `file_name_prefix_not_constant`,
 * `file_name_optional`, `file_name_not_text`, `file_name_unbounded`, `file_name_too_long`.
 */
export type OutputFile = {
  readonly from: "body" | "url" | "base64" | "base64url" | "json" | "text"
  /**
   * D'où part `path`, quand les octets encodés sont dans un élément de liste dont le tiers ne fixe pas la place (`base64`
   * et `base64url` seulement) : chaque étape lit la liste au chemin pointé `list` (de la réponse entière, puis de
   * l'élément de l'étape d'avant) et prend son dernier élément qui soit un objet dont chaque clé de `last` vaut
   * exactement ce texte et d'où les étapes suivantes mènent à un élément. Ni liste ni élément : `file_missing`.
   */
  readonly within?: readonly { readonly list: string; readonly last: { readonly [key: string]: string } }[]
  readonly path?: string
  readonly auth?: "none" | "account"
  readonly origin?: string
  readonly types?: { readonly [extension: string]: readonly string[] }
  readonly name: { readonly header?: string; readonly path?: string; readonly template: string }
  readonly maxBytes: number
  readonly fallbackEncoding?: "windows-1252"
}

export type Output = {
  /** Chemin pointé de la liste dans la réponse. */
  readonly items?: string
  /**
   * Clés retirées, chacune par son chemin (`call.recording`), avant `projection` : relatif à chaque élément de `items`
   * quand il est déclaré, à la réponse entière sinon ; une liste rencontrée se traverse, le reste du chemin valant pour
   * chacun de ses éléments ; une valeur absente, nulle ou scalaire n'a rien à retirer. Une clé qui contient un point ne
   * se désigne pas. Cas communs : `./strip-cases`.
   */
  readonly strip?: readonly string[]
  /**
   * Clés gardées d'un objet embarqué, le reste de la réponse intact : chaque chemin d'un objet (`patient`, à la forme
   * d'un chemin de `strip`) vers la liste des clés que cet objet garde, dans l'ordre de l'objet reçu (une clé listée et
   * absente n'est pas ajoutée). Après `strip`, avant `projection` ; relatif à chaque élément de `items` quand il est
   * déclaré, à la réponse entière sinon ; une liste rencontrée, en chemin ou à la place désignée, se traverse, chacun
   * de ses éléments réduit. Une valeur nulle reste telle quelle, un objet absent fait échouer l'appel (`keepOptional`) ; toute autre valeur qui n'est pas un objet
   * fait échouer l'appel (`keep_not_an_object`), jamais passée telle quelle : une garde de donnée personnelle. Cas
   * communs : `./keep-cases`. Un chemin sous un autre réduit encore ce que l'objet du dessus garde, du plus court au plus
   * long quel que soit l'ordre d'écriture ; l'objet du dessus le plus proche doit garder la clé qui y mène (règle 32).
   */
  readonly keep?: Readonly<Record<string, readonly string[]>>
  /**
   * Chemins de `keep` dont l'objet peut manquer. Sans ce nom, un objet absent (une clé du chemin absente, ou un scalaire
   * en chemin) fait échouer l'appel (`keep_path_missing`) : renommé par l'éditeur, il sortirait entier.
   * Exige `projection`, et ne nomme qu'un objet de premier niveau.
   */
  readonly keepOptional?: readonly string[]
  /** Clés de premier niveau gardées, après `strip` et `keep`. */
  readonly projection?: readonly string[]
  /** Forme d'un enregistrement, après `items`, `strip`, `keep` et `projection`. */
  readonly schema?: JsonSchema
  /** La sortie est un fichier (`OutputFile`), exclusif des cinq autres clés. */
  readonly file?: OutputFile
}

/**
 * Contrôle des arguments avant l'appel ; s'il échoue, rien n'est envoyé et l'hôte rend le refus nommé (`refusal`, un code
 * de `refusals`). `equal_sums` : sur les éléments de la liste `items`, la somme du premier champ égale celle du second ;
 * une chaîne décimale se somme exactement, sans virgule flottante.
 */
export type Check = {
  readonly kind: "equal_sums"
  readonly refusal: string
  readonly items: string
  readonly fields: readonly [string, string]
}

/**
 * Contrôle de la réponse ; s'il échoue, l'hôte rend le refus nommé au lieu de la réponse. `non_empty` : la valeur au
 * chemin pointé `path` existe et n'est ni nulle, ni une chaîne, une liste ou un objet vides. `same_id` : un des
 * identifiants lus aux chemins `paths` est celui de l'argument `argument`, à la casse, à l'encodage (`%C3%A9`) et aux
 * accents près ; une réponse sans identifiant à ces chemins échoue. Avec `type`, le texte au chemin `type.path`, quand la
 * réponse en donne un, est `type.equals`.
 */
export type Expectation =
  | { readonly kind: "non_empty"; readonly refusal: string; readonly path: string }
  | { readonly kind: "same_id"; readonly refusal: string; readonly argument: string; readonly paths: readonly string[]; readonly type?: { readonly path: string; readonly equals: string } }

/**
 * Où lire, dans la réponse d'un appel, la quantité réelle qu'il a coûté : un nombre JSON fini, positif ou nul, au chemin
 * pointé `path`. `scale` (un entier de deux ou plus) : le facteur de la valeur lue à `unit`, la quantité réglée étant la
 * valeur fois `scale`, arrondie à six décimales puis à l'entier supérieur (un coût lu en dollars, réglé en microdollars).
 */
export type CostSettle = { readonly path: string; readonly scale?: number }

/**
 * Le poids d'une valeur, à la place de `times` : chaque élément de `items` compte la somme des poids des valeurs que
 * liste son champ `field` (une liste requise, d'au moins une valeur, sans doublon, dont les valeurs admises sont
 * exactement les clés de `values`). Un poids est un entier d'un ou plus, dans `unit`.
 */
export type CostWeights = { readonly field: string; readonly values: Readonly<Record<string, number>> }

/**
 * Ce que coûte un appel. Avant lui, son pire cas, calculé sur les arguments : `request` et `page`, `quantity` unités (une
 * sans elle) par requête envoyée (une, ou chaque page d'une lecture paginée avec `all_pages`, jusqu'à `max_pages`) ; `item`, la taille de la
 * liste `items` fois celle de la liste `times` (une si absente), deux arguments requis d'au moins un élément, ou la
 * somme, sur les éléments de `items`, des poids des valeurs que chacun liste (`weights`), jamais sur une fonction paginée. Après lui, `settle` : la quantité réelle, lue dans sa réponse ; absente ou illisible, on règle le
 * pire cas ; sans `settle`, `request` et `page` règlent les requêtes envoyées, fois `quantity`. Les deux comptent `unit`,
 * telle que l'éditeur la nomme (`credits`), exigée par `item`, `settle` et `quantity` ; absente, des requêtes (`request`)
 * ou des pages (`page`). `quantity`, un entier de deux ou plus, ne vaut qu'avec `request` et `page`. Ou, sur `request`
 * seulement, plusieurs unités (`units`), chacune avec son pire cas et sa quantité relue : un hôte qui ne lit pas `units`
 * doit refuser la fonction, jamais la compter gratuite ni à une seule unité. Cas communs : `./cost-cases`.
 */
export type Cost =
  | { readonly per: "request" | "page"; readonly quantity?: undefined; readonly unit?: string; readonly settle?: CostSettle; readonly units?: undefined }
  | { readonly per: "request" | "page"; readonly quantity: number; readonly unit: string; readonly settle?: CostSettle; readonly units?: undefined }
  | { readonly per: "item"; readonly items: string; readonly times?: string; readonly unit: string; readonly settle?: CostSettle; readonly weights?: undefined; readonly units?: undefined }
  | { readonly per: "item"; readonly items: string; readonly weights: CostWeights; readonly unit: string; readonly settle?: CostSettle; readonly times?: undefined; readonly units?: undefined }
  | { readonly per: "request"; readonly units: readonly CostUnit[]; readonly quantity?: undefined; readonly unit?: undefined; readonly settle?: undefined }

/**
 * Le pire cas d'une unité : une borne fixe, un entier d'un ou plus (la fenêtre de contexte d'un modèle), ou la valeur
 * d'un argument entier de l'appel qui la borne (`max_output_tokens`), `default` quand l'argument est absent. L'argument
 * est un entier de l'entrée, borné d'un ou plus à un maximum (règle 12 de la fabrique).
 */
export type CostUnitWorst = number | { readonly argument: string; readonly default: number }

/**
 * Une unité d'un coût à plusieurs unités (`units`, `per: "request"` seulement, une seule requête : ni pagination ni
 * travail asynchrone) : `unit`, telle que l'éditeur la nomme (`input_tokens`, `output_tokens`), une fois par fonction ;
 * `worst`, son pire cas ; `settle`, sa quantité réelle lue dans la réponse (même lecture que `Cost.settle`), le pire cas
 * sans elle ou quand elle est illisible. Des quantités, jamais un prix : l'hôte tient le prix de chaque unité.
 */
export type CostUnit = { readonly unit: string; readonly worst: CostUnitWorst; readonly settle?: CostSettle }

/**
 * Une fonction qui soumet un travail, relevé plus tard par `collect` (nom qualifié, une lecture du connecteur dont le seul
 * argument requis est `jobId.to`), appelée avec l'identifiant lu au chemin pointé `jobId.from` de la réponse de la
 * soumission. `withinMs` : le délai de relève après la soumission, au-delà duquel le travail est fini et sa quantité
 * lisible ; exigé quand le coût se règle (`settle`), dont la quantité se lit alors dans les réponses de la relève, sauf
 * `noDeadline` : la référence de l'éditeur dit qu'un travail n'a pas d'échéance, et la réservation court jusqu'à la
 * quantité lue ou jusqu'au plafond que fixe le moteur qui réserve. L'un exclut l'autre.
 */
export type AsyncJob = {
  readonly collect: string
  readonly jobId: { readonly from: string; readonly to: string }
  readonly withinMs?: number
  readonly noDeadline?: true
}

/**
 * Un champ lu avant l'accord, au chemin pointé `path` de la réponse, montré sous `label` : `value`, une valeur simple ou une
 * liste de valeurs simples ; `mail`, un message de courrier (ses en-têtes et l'arbre de ses parties), montré entier ;
 * `list`, une liste dont on ne dit que si elle est vide (`empty`) ou non (`filled`) ; `rows`, une liste d'objets, une ligne
 * par objet, les chemins `fields` lus dans chacun, refusée quand la réponse porte la clé `more` (lue telle quelle, une liste
 * incomplète) ; `text`, un texte entier, lu comme une page avec `html`. Absent chez le service, il refuse l'appel ;
 * `optional`, il se dit non donné.
 */
export type ConfirmField = { readonly path: string; readonly label: string; readonly optional?: true } & (
  | { readonly kind: "value" | "mail"; readonly empty?: never; readonly filled?: never }
  | { readonly kind: "list"; readonly empty: string; readonly filled: string }
  | { readonly kind: "rows"; readonly fields: readonly string[]; readonly more?: string; readonly empty?: never; readonly filled?: never }
  | { readonly kind: "text"; readonly html?: true; readonly empty?: never; readonly filled?: never }
)

/** D'où vient un argument d'une lecture : un argument requis de la fonction, un champ déjà lu, ou une constante. */
export type ConfirmSource = { readonly argument: string } | { readonly field: string } | { readonly value: string | number | boolean }

/**
 * Ce qu'une lecture faite avant l'accord exige de sa réponse, au chemin `path`, et la phrase qui refuse l'appel : `equals`, la
 * valeur exacte, absente comprise dans le refus ; ou `sameNumberAs`, l'argument texte requis de l'appel dont la valeur est le même
 * numéro de téléphone. Deux numéros lisibles et différents refusent l'appel ; quand l'un des deux ne l'est pas, l'hôte ne
 * compare pas, le dit en tête du récapitulatif, et l'appel ne court que sur l'accord donné à ce récapitulatif. Jamais les deux.
 */
export type ConfirmCondition = { readonly path: string; readonly message: string } & (
  | { readonly equals: string | number | boolean; readonly sameNumberAs?: never }
  | { readonly sameNumberAs: string; readonly equals?: never }
)

/**
 * Une lecture faite avant de demander l'accord : `function`, une lecture `GET` du même connecteur (son nom qualifié) ; ses
 * `arguments` ; `require`, ce qu'elle exige de sa réponse ; `show`, ses champs
 * montrés, nommés une fois par fonction. `notFound: "empty"` : le 404 du service vaut une liste vide, pour une lecture qui ne
 * montre que des champs `list` et n'exige rien.
 */
export type ConfirmRead = {
  readonly function: string
  readonly arguments: Readonly<Record<string, ConfirmSource>>
  readonly require?: readonly ConfirmCondition[]
  readonly show: Readonly<Record<string, ConfirmField>>
  readonly notFound?: "empty"
}

/**
 * Un envoi à quelqu'un depuis un compte hébergé jamais partagé (règle 36) : `kind`, la sorte dont l'hôte tient les plafonds
 * (`SendLimits.kinds`) ; `target`, l'argument texte requis qui nomme le destinataire, exigé par `perTargetPerDay` ; `messageId`,
 * le chemin pointé de l'identifiant du message dans la réponse. Un appel est un envoi.
 */
export type Send = { readonly kind: string; readonly target?: string; readonly messageId?: string }

/**
 * Les plafonds d'une sorte d'envoi, par compte hébergé, sur vingt-quatre heures glissantes : `perDay`, tous destinataires réunis
 * (0 ferme la sorte) ; `perTargetPerDay`, vers un même destinataire ; `afterLinkMs`, l'attente après chaque branchement du compte.
 */
export type SendLimit = { readonly perDay: number; readonly perTargetPerDay?: number; readonly afterLinkMs?: number }

/** Les plafonds d'un connecteur : `intervalMs`, l'écart entre deux envois du compte, toutes sortes réunies ; `kinds`, une entrée
 * par sorte que nomment ses fonctions. L'hôte peut changer chaque valeur. */
export type SendLimits = { readonly intervalMs?: number; readonly kinds: { readonly [kind: string]: SendLimit } }

export type ConnectorFunction = {
  /** `<connecteur>.<fonction>`. */
  readonly name: string
  readonly connector: string
  readonly class: FunctionClass
  /**
   * La fonction engage ou détruit (envoi, corbeille, archive, déplacement) : l'hôte la sert sous `<connecteur>_act.<fonction>`,
   * les autres sous `<connecteur>.<fonction>` (lire et simuler, brouillon compris). Une seule description, un seul compte.
   * Valeur résolue : déclarée, sinon `false` pour `read` et `true` pour `write` et `sensitive` ; jamais `false` pour
   * `sensitive`, jamais `true` pour `read`.
   */
  readonly act: boolean
  /**
   * Lecture libre : gratuite chez le tiers et sans effet, ni chez lui ni chez nous ; un hôte peut l'exécuter sans
   * demander l'accord à chaque appel. Toujours une lecture (`class: "read"`, `act: false`) par `GET`, sans corps, sans
   * `cost`, `background` ni `async`, paginée seulement sur un connecteur sans `quota` ni `rateLimit` (règle 28 de la
   * fabrique). Absent : l'hôte demande l'accord comme pour toute autre fonction.
   */
  readonly freeRead?: true
  /**
   * Présent si et seulement si le connecteur a des niveaux d'accès (`OAuthScopes`) : les droits que la fonction exige,
   * tous. `class` dit ce que fait la fonction, `scopes` ce qu'elle exige.
   */
  readonly scopes?: readonly string[]
  /** Anglais : ce que lit l'agent. */
  readonly description: string
  /** JSON Schema 2020-12 de l'entrée, celui de la description : racine `type: object`, `additionalProperties: false`. */
  readonly schema: JsonSchema
  readonly examples: readonly Example[]
  readonly refusals: readonly Refusal[]
  readonly checks?: readonly Check[]
  readonly expect?: readonly Expectation[]
  readonly request: RequestSpec
  /**
   * Délai propre à la fonction, en millisecondes : il remplace `timeoutMs` du connecteur pour chacun de ses appels
   * (chaque page d'une lecture paginée), plus court ou plus long, jamais égal. Absent : celui du connecteur.
   */
  readonly timeoutMs?: number
  /**
   * Fonction longue : l'hôte l'exécute hors de la requête de l'assistant, en tâche de fond, et rend aussitôt un
   * identifiant de travail, que relève sa fonction native `job.read` ; la réponse finale est celle qu'aurait rendue
   * l'appel synchrone (données, fichier rendu, refus). La phrase sur l'identifiant de travail est de l'hôte, jamais de
   * `description`. Toujours avec `timeoutMs`, le délai de l'appel lui-même, file non comprise ; jamais avec `async`, sur
   * la relève d'un travail asynchrone ni avec `pagination` (règle 21 de la fabrique). `confirm` se juge avant la mise en
   * file ; le coût se règle à la fin du travail, `cost.settle` lu sur la réponse finale. Absent : un appel synchrone.
   */
  readonly background?: true
  /** Présent pour une fonction qui soumet un travail relevé plus tard (`AsyncJob`). */
  readonly async?: AsyncJob
  readonly pagination?: Pagination
  readonly output?: Output
  readonly cost?: Cost
  /** Une fonction sensible qui envoie sous plafond : l'hôte compte et liste chaque appel. Jamais avec `sends`. */
  readonly send?: Send
  /**
   * Sans plafond : `true`, la fonction sensible envoie quelque chose à quelqu'un ; `false`, elle n'envoie rien à personne. Sur
   * un connecteur `accountsNeverShared`, chaque fonction sensible porte `send` ou `sends` (règle 36).
   */
  readonly sends?: boolean
  /**
   * La confirmation d'une fonction sensible : le gabarit du résumé que l'hôte remplit, ou `by: "host"`, les deux temps de
   * l'API elle-même (profil hôte seulement, règle 26) : appelée sans le paramètre de query réservé `confirm`, elle répond
   * `202 { status: "needs_confirmation", summary }` sans rien faire ; appelée avec `confirm=true`, elle exécute.
   * `reads` : ce que l'hôte lit chez le service avant de demander l'accord, une à trois lectures, dans l'ordre (règle 34).
   */
  readonly confirm?:
    | { readonly summary: string; readonly reads?: readonly ConfirmRead[]; readonly by?: never }
    | { readonly by: "host"; readonly summary?: never; readonly reads?: never }
  /**
   * Ce que l'hôte doit savoir tenir pour servir la fonction : `confirm.reads` (règle 34), `accountsNeverShared` (règle 35).
   * Un hôte refuse la fonction s'il ne connaît pas cette clé, ou l'une de ses valeurs. Absente : rien de tel.
   */
  readonly requires?: readonly ("confirm.reads" | "accountsNeverShared")[]
}

/** Où lire le solde d'un compte payant dans la réponse de la sonde, et le seuil sous lequel elle n'est pas saine. */
export type ProbeBalance = { readonly path: string; readonly min: number; readonly unit: string }

/** Qui peut porter un compte. */
export type Mode = "platform" | "byo_user" | "byo_org"

/**
 * Comment un compte s'ouvre : son authentification, les champs de son credential (vide pour `oauth2_user` et `none`) et
 * qui peut le porter.
 */
export type AccessFields = {
  readonly auth: Auth
  readonly credential: readonly CredentialField[]
  readonly modes: readonly Mode[]
}

/**
 * Un accès d'un connecteur qui s'ouvre par plusieurs (le compte de service d'une organisation, le consentement d'une
 * personne) : `name`, que l'hôte garde avec chaque compte ouvert par cet accès, `label`, montré à qui connecte, et ses
 * `auth`, `credential` et `modes`. Un compte s'ouvre par un seul accès ; les fonctions, l'adresse et la table d'erreurs
 * sont communes. Les niveaux d'accès (`accessLevels`) sont dans tous les accès ou dans aucun : sans eux, chaque accès
 * ouvre tout le connecteur, et aucune fonction ne porte de `scopes`. `original`, un au plus : l'accès qu'avait le connecteur
 * avant d'en déclarer plusieurs ; l'hôte DOIT ouvrir par lui un compte qui n'en retient aucun, sans réécrire ce compte.
 */
export type Access = { readonly name: string; readonly label: string; readonly original?: true } & AccessFields

/** Un connecteur à un seul accès porte `auth`, `credential` et `modes` ; à plusieurs, `accesses` à leur place. */
export type ConnectorAccess =
  | (AccessFields & { readonly accesses?: undefined })
  | {
      readonly accesses: readonly Access[]
      readonly auth?: undefined
      readonly credential?: undefined
      readonly modes?: undefined
    }

/**
 * Les conditions d'utilisation du service (règle 38) : `url`, la page qui lie un client professionnel, lue le `checkedOn`
 * (AAAA-MM-JJ) ; ou `none`, des données ouvertes (`open_data`), un éditeur qui n'en
 * publie pas (`no_terms`), ou une page qui n'a pas été trouvée (`not_found`).
 */
export type ConnectorTerms =
  | { readonly url: string; readonly checkedOn: string; readonly none?: never }
  | { readonly none: "open_data" | "no_terms" | "not_found"; readonly url?: never; readonly checkedOn?: never }

export type Connector = ConnectorAccess & {
  readonly name: string
  readonly label: string
  readonly namespace: string
  /** Version du fichier de description, semver. */
  readonly version: string
  /** Version de l'API du tiers, telle que l'éditeur la nomme. */
  readonly apiVersion: string
  /** Ce que l'agent lit de l'outil entier, en anglais : 1 à 2 000 caractères. */
  readonly description?: string
  /** Domaine de l'outil, d'où un écran tire son logo (`example.com`). */
  readonly logoDomain?: string
  /** Logo de l'outil, `connectors/<nom>/logo.png` : PNG carré 64 × 64, 16 Ko au plus, en base64 sans préfixe `data:`. */
  readonly logo?: string
  /**
   * Les conditions d'utilisation du service. Absentes d'une définition Custom API.
   */
  readonly terms?: ConnectorTerms
  /**
   * Racine des chemins, gabarit possible sur les réglages (`https://{domain}.example.net`, `{server}`) et sur l'identité
   * du compte, après l'hôte (`https://api.example.com/v2/{account_id}`). Absente quand `baseUrls` la remplace, ou quand
   * toutes les fonctions sont écrites à la main.
   */
  readonly baseUrl?: string
  /** Racine des chemins par valeur d'un réglage `choice` (une région) ; chacune peut citer l'identité du compte. */
  readonly baseUrls?: UrlsBySetting
  /** Présente pour un compte rattaché chez un tiers qui héberge les comptes de ses utilisateurs. */
  readonly accountIdentity?: AccountIdentity
  /**
   * `true` : chaque compte n'est qu'à sa personne et ne se partage jamais (ni compte d'organisation ou d'équipe, ni règle
   * de partage) ; chaque accès s'ouvre par chacun pour soi, jamais en `byo_org` (règle 35). Absente : le partage reste ouvert.
   */
  readonly accountsNeverShared?: true
  /** Les plafonds par défaut de ce qu'envoient ses fonctions ; présents si et seulement si l'une porte `send` (règle 36). */
  readonly sendLimits?: SendLimits
  readonly settings?: readonly Setting[]
  readonly timeoutMs: number
  readonly queryArrays?: "repeat" | "brackets" | "comma"
  /**
   * En-têtes de toute requête du connecteur ; jamais l'en-tête d'authentification. Une valeur peut citer un réglage
   * `choice` ou `text` du compte en `{nom}` (`ZANALYTICS-ORGID: "{org_id}"`) : l'hôte DOIT la résoudre sur les
   * réglages du compte, comme un gabarit d'adresse, et ne jamais envoyer le gabarit tel quel.
   */
  readonly headers?: ConstantHeaders
  /** Débit maximal que le tiers accepte, par credential : `requests` requêtes par fenêtre de `intervalMs`. */
  readonly rateLimit?: { readonly requests: number; readonly intervalMs: number }
  readonly quota?: { readonly [key: string]: unknown }
  readonly errors: readonly ApiError[]
  /**
   * La sonde d'une connexion : `function` (nom qualifié, une lecture sans argument requis) appelée avec `{}`, jamais
   * décomptée d'un quota ; chaque chemin de `nonEmpty` doit être présent et non vide dans sa réponse. `balance`, le
   * solde d'un compte payant : un nombre au chemin `path` de sa réponse, sain à `min` ou au-dessus, en `unit` ; sous
   * `min`, absent ou qui n'est pas un nombre, la sonde n'est pas saine. Sa fonction ne déclare alors aucun coût.
   */
  readonly probe?: { readonly function: string; readonly nonEmpty: readonly string[]; readonly balance?: ProbeBalance }
  readonly exposure?: { readonly mode?: "per_action" | "per_connector" | "via_call"; readonly tool?: string }
  /** Les fonctions générées ; une fonction que la fabrique ne sait pas traduire n'y est pas. */
  readonly functions: readonly ConnectorFunction[]
}

export function defineFunction<F extends ConnectorFunction>(definition: F): F {
  return definition
}

export function defineConnector<C extends Connector>(definition: C): C {
  return definition
}
