Généré par la fabrique depuis `connectors/*/connector.yaml`. Ne pas modifier : lancer `python -m fabrique`.

# La carte du parc

Une ligne par connecteur décrit, par ordre alphabétique. Le type se déduit de la description, première règle qui s'applique :

1. `auth.kind: oauth2_user` : connexion d'une personne (OAuth) ;
2. `auth.kind: oauth2_client_credentials` ou `oauth2_refresh_token` : application du client (OAuth entre machines) ;
3. `auth.kind: oauth2_jwt_bearer` : compte de service (assertion signée) ;
4. `auth.kind: session_login` : compte utilisateur (identifiant et mot de passe) ;
5. un champ du `credential` en `holder: host` : clé de l'hôte ;
6. `auth.kind: none` : sans clé ;
7. sinon (`api_key`, `bearer`, `basic`) : clé.

Un connecteur à plusieurs accès (`accesses`) a le type de chacun, et compte dans « Par type » pour chacun.

« Clé de la plateforme » : `modes` contient `platform`. Fonctions : par `class` (lecture, écriture, sensible). Sonde : `probe`, et son solde `probe.balance`. Avec coût : les fonctions qui portent `cost`. Niveaux d'accès : `auth.access_levels`. Non générées : les fonctions que la fabrique saute, nommées par `python -m fabrique`.

| connecteur | libellé | version | type | clé de la plateforme | fonctions | lecture | écriture | sensible | sonde | avec coût | niveaux d'accès | non générées |
| --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | --- | ---: | --- | ---: |
| `affinity` | Affinity | 1.0.3 | clé | non | 33 | 24 | 7 | 2 | non | 0 | non | 0 |
| `aircall` | Aircall | 1.1.2 | clé | non | 20 | 20 | 0 | 0 | non | 20 | non | 0 |
| `allo` | Allo | 2.0.0 | clé | non | 94 | 39 | 41 | 14 | oui | 1 | non | 0 |
| `alma` | Alma | 1.0.3 | clé | non | 3 | 3 | 0 | 0 | oui | 3 | non | 0 |
| `amplemarket` | Amplemarket | 1.0.4 | clé | non | 48 | 28 | 15 | 5 | oui | 48 | non | 0 |
| `amplitude` | Amplitude | 1.2.3 | clé | non | 16 | 16 | 0 | 0 | non | 0 | non | 0 |
| `apollo` | Apollo.io | 1.2.6 | clé | non | 33 | 17 | 12 | 4 | non | 33 | non | 0 |
| `attio` | Attio | 1.5.1 | clé | non | 50 | 29 | 13 | 8 | oui | 50 | non | 0 |
| `brevo` | Brevo | 2.1.5 | clé | non | 63 | 37 | 16 | 10 | oui | 63 | non | 0 |
| `claap` | Claap | 1.0.5 | clé | non | 6 | 5 | 0 | 1 | non | 6 | non | 0 |
| `companies_house` | Companies House (UK) | 1.0.1 | clé | oui | 16 | 16 | 0 | 0 | oui | 0 | non | 0 |
| `crisp` | Crisp | 1.1.5 | clé | non | 28 | 20 | 5 | 3 | oui | 28 | non | 0 |
| `dataforseo` | DataForSEO | 1.0.9 | clé | oui | 62 | 59 | 3 | 0 | oui, avec solde | 50 | non | 0 |
| `demodesk` | Demodesk | 1.0.5 | clé | non | 9 | 9 | 0 | 0 | oui | 0 | non | 0 |
| `discord` | Discord | 1.0.2 | clé | non | 4 | 3 | 0 | 1 | oui | 4 | non | 0 |
| `dropcontact` | Dropcontact | 1.0.2 | clé | oui | 3 | 2 | 1 | 0 | oui, avec solde | 1 | non | 0 |
| `elevenlabs` | ElevenLabs | 1.0.5 | clé | non | 4 | 4 | 0 | 0 | oui | 4 | non | 0 |
| `emailbison` | EmailBison | 1.0.5 | clé | non | 42 | 23 | 11 | 8 | oui | 0 | non | 0 |
| `fillout` | Fillout | 1.0.4 | clé | non | 8 | 4 | 1 | 3 | oui | 8 | non | 0 |
| `fod` | France Open Data | 3.3.2 | clé ou connexion d'une personne (OAuth) | oui | 106 | 106 | 0 | 0 | oui | 106 | non | 0 |
| `folk` | folk | 1.0.6 | clé | non | 62 | 23 | 21 | 18 | oui | 62 | non | 0 |
| `fullenrich` | FullEnrich | 2.0.3 | clé | non | 2 | 1 | 1 | 0 | non | 1 | non | 0 |
| `gemini` | Google Gemini Images | 2.0.1 | clé | non | 3 | 1 | 2 | 0 | oui | 0 | non | 0 |
| `gmail` | Gmail | 2.6.0 | connexion d'une personne (OAuth) | non | 17 | 9 | 5 | 3 | non | 17 | oui | 0 |
| `gocardless` | GoCardless | 1.0.3 | clé | non | 9 | 9 | 0 | 0 | oui | 0 | non | 0 |
| `google_calendar` | Google Calendar | 1.2.0 | connexion d'une personne (OAuth) | non | 7 | 4 | 0 | 3 | non | 7 | oui | 0 |
| `google_chat` | Google Chat | 1.0.0 | connexion d'une personne (OAuth) | non | 7 | 5 | 0 | 2 | non | 7 | oui | 0 |
| `google_docs` | Google Docs | 1.0.3 | connexion d'une personne (OAuth) | non | 5 | 1 | 3 | 1 | non | 5 | oui | 0 |
| `google_drive` | Google Drive | 1.5.0 | connexion d'une personne (OAuth) | non | 18 | 8 | 5 | 5 | non | 18 | oui | 0 |
| `google_drive_files` | Google Drive (selected files) | 1.0.2 | connexion d'une personne (OAuth) | non | 20 | 9 | 4 | 7 | non | 20 | non | 0 |
| `google_search_console` | Google Search Console | 2.0.3 | compte de service (assertion signée) ou connexion d'une personne (OAuth) | non | 6 | 5 | 1 | 0 | oui | 6 | oui | 0 |
| `google_sheets` | Google Sheets | 1.1.0 | connexion d'une personne (OAuth) | non | 5 | 2 | 2 | 1 | non | 5 | oui | 0 |
| `google_slides` | Google Slides | 1.0.2 | connexion d'une personne (OAuth) | non | 7 | 1 | 4 | 2 | non | 7 | oui | 0 |
| `granola` | Granola | 1.0.4 | clé | non | 8 | 5 | 2 | 1 | oui | 8 | non | 0 |
| `heyreach` | HeyReach | 1.0.7 | clé | non | 32 | 20 | 4 | 8 | oui | 0 | non | 0 |
| `higgsfield` | Higgsfield | 1.1.7 | clé | non | 5 | 2 | 2 | 1 | oui | 5 | non | 0 |
| `hubspot` | HubSpot | 2.0.0 | clé ou connexion d'une personne (OAuth) | non | 25 | 13 | 7 | 5 | non | 25 | non | 0 |
| `hunter` | Hunter.io | 2.0.1 | clé | non | 4 | 1 | 3 | 0 | oui, avec solde | 3 | non | 0 |
| `instantly` | Instantly | 1.1.4 | clé | non | 36 | 21 | 6 | 9 | oui | 0 | non | 0 |
| `jefacture` | jefacture.com | 1.0.2 | connexion d'une personne (OAuth) | non | 11 | 11 | 0 | 0 | non | 11 | non | 0 |
| `klaviyo` | Klaviyo | 1.0.5 | clé | non | 25 | 19 | 2 | 4 | oui | 25 | non | 0 |
| `lemlist` | lemlist | 3.0.3 | clé | non | 129 | 59 | 34 | 36 | oui | 129 | non | 0 |
| `linear` | Linear | 2.0.0 | clé ou connexion d'une personne (OAuth) | non | 27 | 12 | 9 | 6 | oui | 0 | non | 0 |
| `linkedin_unipile` | LinkedIn (Unipile) | 1.11.0 | clé de l'hôte | oui | 59 | 38 | 6 | 15 | oui | 0 | non | 0 |
| `mailpool` | Mailpool | 2.0.5 | clé | non | 22 | 16 | 6 | 0 | non | 22 | non | 0 |
| `malibou` | Malibou | 1.0.2 | clé | non | 4 | 4 | 0 | 0 | oui | 4 | non | 0 |
| `mento` | mento | 1.0.1 | connexion d'une personne (OAuth) | non | 5 | 5 | 0 | 0 | oui | 0 | non | 0 |
| `meta_ads` | Meta Ads | 1.1.3 | clé | non | 8 | 8 | 0 | 0 | non | 0 | non | 0 |
| `metricool` | Metricool | 2.0.1 | clé | non | 13 | 9 | 1 | 3 | oui | 13 | non | 0 |
| `microsoft` | Microsoft 365 (SharePoint, OneDrive) | 4.0.1 | connexion d'une personne (OAuth) | non | 13 | 13 | 0 | 0 | non | 13 | non | 0 |
| `microsoft_app` | Microsoft 365 mail (application access) | 1.0.4 | application du client (OAuth entre machines) | non | 6 | 4 | 1 | 1 | non | 0 | non | 0 |
| `mistral` | Mistral AI | 2.0.0 | clé de l'hôte | oui | 1 | 1 | 0 | 0 | non | 1 | non | 0 |
| `modjo` | Modjo | 2.0.4 | clé | non | 29 | 26 | 2 | 1 | oui | 29 | non | 0 |
| `mux` | Mux | 1.0.4 | clé | non | 5 | 3 | 2 | 0 | oui | 5 | non | 0 |
| `nextmotion` | Nextmotion | 7.0.0 | clé | non | 126 | 69 | 36 | 21 | non | 0 | non | 0 |
| `notion` | Notion | 2.0.0 | clé ou connexion d'une personne (OAuth) | non | 23 | 10 | 10 | 3 | non | 23 | non | 0 |
| `onoff` | Onoff Business | 1.0.2 | clé | non | 18 | 14 | 3 | 1 | oui | 0 | non | 0 |
| `openai` | OpenAI Images | 2.1.1 | clé | non | 3 | 1 | 2 | 0 | oui | 0 | non | 0 |
| `origami` | Origami | 1.0.4 | clé | non | 19 | 12 | 2 | 5 | oui | 19 | non | 0 |
| `outlook` | Outlook mail | 1.0.1 | connexion d'une personne (OAuth) | non | 17 | 9 | 6 | 2 | non | 17 | oui | 0 |
| `outlook_calendar` | Outlook Calendar | 1.0.0 | connexion d'une personne (OAuth) | non | 9 | 5 | 0 | 4 | non | 9 | oui | 0 |
| `pappers` | Pappers | 1.0.3 | clé | non | 4 | 4 | 0 | 0 | oui | 3 | non | 0 |
| `pastel` | Pastel | 1.0.1 | clé | non | 12 | 6 | 1 | 5 | oui | 12 | non | 0 |
| `payfit` | PayFit | 2.0.1 | clé | non | 22 | 16 | 0 | 6 | oui | 22 | non | 0 |
| `pennylane` | Pennylane | 2.5.1 | clé | non | 125 | 78 | 32 | 15 | oui | 125 | non | 0 |
| `pennylane_firm` | Pennylane (firm) | 1.1.4 | clé | non | 8 | 6 | 1 | 1 | oui | 8 | non | 0 |
| `pharow` | Pharow | 1.0.1 | clé | non | 8 | 3 | 5 | 0 | oui, avec solde | 7 | non | 0 |
| `pipecorn` | Pipecorn | 1.3.3 | clé | non | 26 | 11 | 12 | 3 | oui, avec solde | 5 | non | 0 |
| `qonto` | Qonto | 1.0.3 | clé | non | 20 | 20 | 0 | 0 | oui | 20 | non | 0 |
| `salesforce` | Salesforce | 1.2.1 | connexion d'une personne (OAuth) | non | 9 | 5 | 3 | 1 | non | 9 | non | 0 |
| `sellsy` | Sellsy | 1.1.1 | application du client (OAuth entre machines) | non | 2 | 2 | 0 | 0 | non | 2 | non | 0 |
| `seranking` | SE Ranking | 1.1.1 | clé | non | 24 | 11 | 13 | 0 | oui, avec solde | 11 | non | 0 |
| `serper` | Serper | 1.1.3 | clé | oui | 12 | 12 | 0 | 0 | non | 12 | non | 0 |
| `serper_scrape` | Serper (page reader) | 1.0.0 | clé | oui | 1 | 1 | 0 | 0 | non | 1 | non | 0 |
| `sirene` | INSEE Sirene | 1.0.2 | clé | oui | 3 | 3 | 0 | 0 | oui | 0 | non | 0 |
| `sivan` | Sivan | 1.1.1 | clé | non | 7 | 7 | 0 | 0 | oui | 7 | non | 0 |
| `skipcall` | Skipcall | 1.0.3 | clé | non | 44 | 27 | 14 | 3 | oui | 0 | non | 0 |
| `slack` | Slack | 2.2.1 | clé ou connexion d'une personne (OAuth) | non | 25 | 11 | 6 | 8 | oui | 25 | non | 0 |
| `slack_user` | Slack (personal token) | 2.2.1 | clé ou connexion d'une personne (OAuth) | non | 20 | 7 | 6 | 7 | oui | 20 | non | 0 |
| `thejobsapi` | The Jobs API | 1.0.1 | clé | non | 1 | 0 | 1 | 0 | non | 1 | non | 0 |
| `threecx` | 3CX | 2.0.0 | application du client (OAuth entre machines) | non | 2 | 2 | 0 | 0 | non | 2 | non | 0 |
| `typeform` | Typeform | 1.2.5 | clé | non | 12 | 6 | 1 | 5 | non | 12 | non | 0 |
| `whatsapp_unipile` | WhatsApp (Unipile) | 1.2.2 | clé de l'hôte | oui | 8 | 6 | 0 | 2 | oui | 0 | non | 0 |
| `wttj_ats` | Welcome to the Jungle ATS | 1.0.3 | clé | non | 10 | 7 | 3 | 0 | non | 0 | non | 0 |
| `yousign` | Yousign | 1.1.5 | clé | non | 13 | 5 | 7 | 1 | oui | 0 | non | 0 |
| `zeendoc` | Zeendoc | 1.0.1 | compte utilisateur (identifiant et mot de passe) | non | 7 | 7 | 0 | 0 | oui | 7 | non | 0 |
| `zohoanalytics` | Zoho Analytics | 1.0.3 | application du client (OAuth entre machines) | non | 4 | 4 | 0 | 0 | oui | 0 | non | 0 |
| `zohocrm` | Zoho CRM | 1.0.2 | application du client (OAuth entre machines) | non | 10 | 7 | 3 | 0 | oui | 0 | non | 0 |
| `zohocrm_user` | Zoho CRM (personal account) | 1.0.0 | connexion d'une personne (OAuth) | non | 7 | 7 | 0 | 0 | oui | 0 | non | 0 |
| `zohodesk` | Zoho Desk | 1.0.3 | application du client (OAuth entre machines) | non | 21 | 17 | 4 | 0 | oui | 0 | non | 0 |
| `zohodesk_articles` | Zoho Desk Articles | 1.0.0 | application du client (OAuth entre machines) | non | 3 | 3 | 0 | 0 | oui | 0 | non | 0 |
| `zohodesk_user` | Zoho Desk Articles (personal account) | 1.0.0 | connexion d'une personne (OAuth) | non | 3 | 3 | 0 | 0 | oui | 0 | non | 0 |
| **total : 92** |  |  |  |  | 1971 | 1256 | 431 | 284 |  | 1252 |  | 0 |

## Par type

| type | connecteurs | fonctions |
| --- | ---: | ---: |
| connexion d'une personne (OAuth) | 23 | 392 |
| application du client (OAuth entre machines) | 7 | 48 |
| compte de service (assertion signée) | 1 | 6 |
| compte utilisateur (identifiant et mot de passe) | 1 | 7 |
| clé de l'hôte | 3 | 68 |
| sans clé | 0 | 0 |
| clé | 64 | 1682 |

## Servies en TypeScript seulement

Absentes de la sortie Python, dont le client ne sait pas les faire (`fabrique/forward.py`) :

- `gmail.create_forward_draft`
