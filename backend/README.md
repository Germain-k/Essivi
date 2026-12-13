# ESSIVIVI-Sarl : backend API

API FastAPI (Python 3.12) pour la plateforme de gestion et de reporting des ventes de boissons :
application web du gestionnaire, application mobile livreur, application mobile client.

- Clean Architecture (domaine / application / infrastructure / présentation)
- Gestion stricte des droits : RBAC par permissions + périmètre de données + refus par défaut
- Authentification à deux facteurs obligatoire (OTP SMS/e-mail, ou TOTP pour admin/gestionnaire)
- Base SQLite en développement, **PostgreSQL / Supabase** en production (aucun changement de code)

## Versions (vérifiées sur PyPI le 28/11/2026, épinglées dans `requirements.txt`)

FastAPI 0.165.0, Starlette 1.10.0, Pydantic 2.14.4, SQLAlchemy 2.1.9 (async), Alembic 1.20.1,
asyncpg 0.32.0, PyJWT 2.15.1, pwdlib 0.4.2 (Argon2id), pyotp 2.12.2, cryptography 50.0.2, Uvicorn 0.54.0, greenlet 3.5.6 (requis par SQLAlchemy async).

## Démarrage rapide (développement)

### Windows (PowerShell)

```powershell
py -3.12 -m venv .venv                    # ou : python -m venv .venv
.venv\Scripts\Activate.ps1                # si refusé : Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
python -m pip install --upgrade pip
python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
python -m alembic upgrade head            # crée le schéma
python -m app.cli create-admin --name "Responsable" --phone 90123456 --email resp@essivivi.tg
python -m uvicorn app.main:app_factory --factory --reload
```

### Linux / macOS

```bash
python3.12 -m venv .venv && source .venv/bin/activate
python -m pip install -r requirements-dev.txt
cp .env.example .env
python -m alembic upgrade head
python -m app.cli create-admin --name "Responsable" --phone 90123456 --email resp@essivivi.tg
python -m uvicorn app.main:app_factory --factory --reload
```

Documentation interactive : http://localhost:8000/docs (désactivée en production).
En développement, les codes 2FA sont écrits dans les logs du serveur (jamais renvoyés par l'API).

Tests : `pytest` (66+ tests, SQLite). Sur PostgreSQL : `TEST_DATABASE_URL=postgresql://... pytest`.

## Architecture

```
app/
├── domain/            Règles métier pures, sans dépendance framework
│   ├── entities.py        Entités (dataclasses)
│   ├── permissions.py     MATRICE DES DROITS (source de vérité unique)
│   ├── rules.py           Normalisation téléphone, politique de mot de passe, distance GPS
│   └── errors.py          Erreurs métier (sans notion de HTTP)
├── application/       Cas d'usage ; ne connaît que des interfaces (ports)
│   ├── ports.py           Repositories, hachage, jetons, envoi OTP : des Protocols
│   ├── principal.py       Identité authentifiée + périmètre de données (Scope)
│   └── use_cases/         auth, users, catalog, clients, orders, deliveries, stock, reporting, audit
├── infrastructure/    Implémentations concrètes
│   ├── db/                Modèles SQLAlchemy, moteur (réglages Supabase)
│   ├── repositories/      Dépôts SQL + requêtes d'agrégation du reporting
│   ├── security/          Argon2, JWT, OTP (HMAC), TOTP chiffré (Fernet)
│   └── notifications/     Envoi des codes (logs en dev, passerelle SMS HTTP en prod)
├── presentation/      FastAPI : routeurs, schémas stricts, dépendances d'autorisation, erreurs
├── container.py       Composition root (assemblage des dépendances)
└── main.py            create_app()
migrations/            Alembic (schéma + RLS Supabase)
tests/                 Authentification, RBAC, règles métier, configuration
```

Règle de dépendance : `presentation → application → domain` et `infrastructure → application/domain`.
Le domaine et l'application n'importent ni FastAPI ni SQLAlchemy : changer de base ou de framework ne les touche pas.

## Modèle de sécurité

### Authentification
1. `POST /auth/login` (identifiant + mot de passe) renvoie un **jeton de défi** (5 min) : aucun accès à ce stade.
2. Un code à 6 chiffres est envoyé (SMS/e-mail), ou demandé à l'application TOTP si elle est activée.
3. `POST /auth/2fa/verify` renvoie un jeton d'accès (15 min) et un refresh token opaque (30 jours).

Mesures : Argon2id ; verrouillage 15 min après 5 échecs (mot de passe ou code) ; message d'erreur identique
si le compte n'existe pas (et temps de réponse égalisé) ; OTP haché (HMAC), 5 min, 5 essais, usage unique ;
refresh tokens hachés en base, **rotation à chaque usage, réutilisation = révocation de toutes les sessions** ;
changement de mot de passe forcé à la première connexion (tout est bloqué sauf `/auth/change-password`) ;
secret TOTP chiffré au repos ; jetons à audience séparée (un jeton de défi ne peut pas servir d'accès).

### Autorisation (trois verrous successifs)
1. **Permission** : chaque route déclare son droit (`perm(Permission.X)`), vérifié avant d'entrer dans le cas d'usage.
2. **Périmètre de données** : les cas d'usage filtrent selon le profil (admin/gestionnaire : tout ; livreur : ses clients,
   ses livraisons ; client : ses propres données). Hors périmètre, la réponse est **404** et non 403 : on ne révèle pas l'existence.
3. **Droits relus en base à chaque requête** : blocage d'un compte, désactivation d'un agent, changement de mot de passe ou
   « déconnexion de tous les appareils » sont effectifs immédiatement (le jeton ne porte que `sub` et `token_version`).

### Matrice des droits

| Capacité | Admin | Gestionnaire | Livreur | Client |
|---|:-:|:-:|:-:|:-:|
| Gérer comptes, rôles, agents ; journal d'audit | oui | non | non | non |
| Zones, catalogue et prix (écriture) | oui | non | non | non |
| Voir prix d'achat et stock exact | oui | oui | non | non |
| Mouvements de stock | oui | oui | non | non |
| Clients : créer / valider / réaffecter | oui | oui | créer (les siens) | non |
| Commandes : créer | oui | oui | pour ses clients | pour lui |
| Commandes : confirmer / affecter / annuler | oui | oui | non | annuler si en attente |
| Saisir une livraison | pour un agent | pour un agent | la sienne | non |
| Annuler une livraison, remise > plafond | oui | oui | non | non |
| Encaisser un paiement | oui | oui | ses livraisons | non |
| Tableau de bord global, classement des agents | oui | oui | non | non |
| Tableau de bord personnel | non | non | oui | non |

Toutes les entrées sont validées strictement (`extra="forbid"` : pas de mass-assignment). Les prix viennent toujours du
catalogue serveur, jamais du mobile. Les actions sensibles sont inscrites au journal d'audit (auteur, IP, date).

## Règles métier implémentées (cf. cahier des charges)

- RG2 téléphone client unique (normalisé +228) ; RG5/RG6 totaux et reste dû calculés côté serveur
- RG7 point de dépôt le plus rentable : critère paramétrable (`margin` par défaut, `revenue`, `collected`)
- RG8 livraison validée non modifiable : annulation tracée (motif, auteur), stock restitué
- RG12 remise plafonnée à `MAX_DISCOUNT_PERCENT` (5 %) pour les livreurs ; dépassement par le gestionnaire (saisie back-office)
- **Idempotence hors ligne** : le mobile génère un `client_ref` ; rejouer la file ne crée jamais de doublon (réponse 200)
- Stock : décrément atomique (jamais négatif, même en concurrence) ; GPS obligatoire pour un livreur ;
  livraison à plus de `GPS_MAX_DISTANCE_M` du point enregistré marquée `gps_flagged`

## Déploiement sur Supabase

1. Créez le projet Supabase, puis récupérez les chaînes de connexion (Project > Connect).
2. Renseignez `.env` / variables d'environnement (voir `.env.example`) : `ENVIRONMENT=production`, les 3 secrets,
   `DATABASE_URL` (pooler transaction, port 6543, `DB_POOLER_MODE=transaction`) et `MIGRATION_DATABASE_URL`
   (connexion directe ou pooler session, port 5432). Le mode transaction désactive automatiquement les prepared statements.
3. `alembic upgrade head` : crée le schéma **et active le RLS sur toutes les tables sans politique**. L'API REST publique
   de Supabase (PostgREST, clé `anon`) ne peut donc rien lire ; seul ce backend, qui se connecte avec le rôle `postgres`,
   accède aux données. Ne mettez jamais la clé `service_role` dans une application mobile ou web.
4. `python -m app.cli create-admin ...` pour le premier administrateur.
5. Lancez l'API (`Dockerfile` fourni) derrière un reverse proxy HTTPS ; définissez `FORWARDED_ALLOW_IPS` sur l'IP du proxy.

Les migrations et toute la suite de tests ont été validées sur PostgreSQL 16 (compatible Supabase).

## Principaux endpoints (préfixe `/api/v1`)

`/auth/*` (login, 2fa/verify, 2fa/resend, refresh, logout, change-password, password-reset, totp, register-client, me) ·
`/users` · `/agents` · `/zones` · `/products` · `/clients` (+ `/depot-points`) · `/orders` · `/deliveries` (+ `/payments`) ·
`/stock/movements` · `/dashboard/{summary,deliveries,top-depot-points,agents,sales-by-category,map}` · `/audit-logs`.

Le tableau `/dashboard/deliveries` fournit exactement les colonnes demandées : identifiant agent, téléphone et adresse du
client, GPS du point de dépôt, quantités, types de boissons, montant perçu, heure de dépôt.

## Limites connues et prochaines étapes

- **Fournisseur SMS** : `HttpSmsOtpSender` est une passerelle HTTP générique à adapter au fournisseur retenu ; en production
  l'API refuse de démarrer sans `SMS_GATEWAY_URL`. Paiement mobile (T-Money, Flooz) : les paiements sont enregistrés, pas encore
  collectés via les API des opérateurs.
- Non inclus dans ce lot : tournées et clôture de tournée, notifications push, « appareil de confiance » 30 jours,
  exports PDF/Excel, stock par véhicule, consignes d'emballages.
- Pas de limitation de débit par IP dans l'application (le verrouillage par compte existe) : à placer au niveau du reverse proxy.
- Le plafond de remise est refusé aux livreurs sans circuit d'approbation : le gestionnaire saisit la livraison à leur place.
