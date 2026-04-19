### Setup Streamlit (local + cloud)

Pour que l’application fonctionne correctement, il faut configurer Streamlit à la fois en local et sur Streamlit Cloud, en utilisant un système de secrets.

#### 1. Configuration locale

À la racine du projet Git, créer un dossier nommé `.streamlit`. À l’intérieur, ajouter deux fichiers :

* `secrets.toml`
* `config.toml`

##### `secrets.toml`

Ce fichier contient toutes les informations sensibles nécessaires au fonctionnement de l’application. Il doit être rempli progressivement au fur et à mesure du setup (AWS, Claude, Cognito, etc.).

Exemple de structure :

```
AWS_ACCESS_KEY_ID = ""
AWS_SECRET_ACCESS_KEY = "" 
AWS_DEFAULT_REGION = "us-east-1"
ANTHROPIC_API_KEY = ""

[cognito]
domain = ""
client_id = ""
client_secret = ""
redirect_uri = "" 
token_url = ""
```

Toutes les valeurs doivent être complétées avec les bonnes informations au fur et à mesure des étapes suivantes du setup.

##### `config.toml`

Ce fichier sert à configurer l’apparence de l’application :

```
[theme]
base="dark"
primaryColor="#9B0014"
```

Une fois ces fichiers en place, l’application peut être lancée en local avec :

```
streamlit run streamlit_app.py
```

---

#### 2. Création du compte Streamlit Cloud

Créer un compte sur Streamlit Cloud (via GitHub). L’authentification se fait directement avec le compte GitHub utilisé pour héberger le repository.

Une fois connecté :

* Donner accès au repository contenant le projet
* Vérifier que le repo est bien visible dans l’interface Streamlit Cloud

---

#### 3. Déploiement de l’application

Dans Streamlit Cloud :

1. Cliquer sur **“New app”**
2. Sélectionner le repository GitHub
3. Choisir la branche (généralement `main`)
4. Indiquer le fichier d’entrée (ex: `streamlit_app.py`)
5. Lancer le déploiement

Streamlit va automatiquement builder et lancer l’application.

---

#### 4. Configuration des secrets sur Streamlit Cloud

Une fois l’application déployée :

1. Aller dans le projet déployé
2. Cliquer sur **“Settings”**
3. Aller dans la section **“Secrets”**

Copier exactement le contenu du `secrets.toml` local dans cet espace.

Important :

* Le format doit être strictement respecté (TOML)
* Toutes les clés doivent être présentes
* Les valeurs doivent correspondre à celles utilisées localement

---

#### 5. Synchronisation local / cloud

À chaque ajout de nouvelle clé (ex: AWS, Cognito, etc.) :

* Ajouter la valeur dans `.streamlit/secrets.toml` en local
* Répliquer manuellement la même entrée dans Streamlit Cloud → “Secrets”

Cela garantit que :

* L’application fonctionne en local
* L’application fonctionne en production

---

Une fois cette configuration complétée, le déploiement est entièrement fonctionnel et l’application peut être utilisée à condition que le restant des consignes soient faites également (sinon l'application va bien pouvoir se lancer, mais il y aura évidemment énormément de bugs). 

Pour ce qui est de la version locale, celle-ci pourra être utilisée pendant le développement pour tester des nouvelles features ou débugger.

### Setup Claude API (Anthropic)

La première étape consiste à configurer l’accès à l’API de Claude, qui est utilisée dans l’application pour effectuer les appels LLM.

Commencer par créer un compte sur le site d’Anthropic. Une fois le compte créé, il faut ajouter une méthode de paiement dans les paramètres de facturation afin d’activer l’utilisation de l’API. Sans cela, les appels ne fonctionneront pas.

Ensuite, accéder à la section dédiée aux clés API (API Keys) dans le dashboard. Générer une nouvelle clé API et la copier immédiatement, car elle ne sera pas affichée de nouveau par la suite.

Cette clé doit ensuite être ajoutée dans les secrets de Streamlit Cloud. Dans l’interface du projet Streamlit, aller dans les paramètres (Settings), puis dans la section “Secrets”. Ajouter une entrée avec un nom explicite (par exemple `ANTHROPIC_API_KEY`) et coller la clé correspondante.

Une fois cette étape complétée, l’application pourra accéder à Claude directement via les variables d’environnement définies dans Streamlit, sans nécessiter de configuration supplémentaire dans le code. Les informations comme le nom du modèle sont déjà entrées dans le code (vous pouvez le changer si vous voulez) et la clé API est trouvée directement dans les secrets streamlit de l'application.

### Setup AWS (IAM, S3, Cognito)

Cette partie permet de reconstruire بالكامل l’infrastructure AWS nécessaire au fonctionnement de l’application.

---

## 1. Création du compte AWS

Créer un compte AWS via le site officiel.
Lors de la création :

* Fournir une adresse email
* Ajouter une méthode de paiement (obligatoire)
* Compléter la vérification d’identité

Une fois connecté, utiliser la région **us-east-1** (cohérente avec le projet).

---

## 2. Création d’un utilisateur IAM (IMPORTANT)

Ne jamais utiliser le compte root pour l’application.

### Étapes :

1. Aller dans **IAM → Users**
2. Cliquer sur **Create user**
3. Nommer l’utilisateur (ex: `streamlit-app`)
4. Cocher **Programmatic access** (accès via API / boto3)

Une fois créé :

* Générer une **Access Key**
* Copier :

  * `AWS_ACCESS_KEY_ID`
  * `AWS_SECRET_ACCESS_KEY`

Ces valeurs iront dans les secrets Streamlit.

---

## 3. Ajout des permissions S3 (Policy)

### Méthode recommandée : Inline Policy

1. Aller dans l’utilisateur IAM créé
2. Onglet **Permissions**
3. Cliquer sur **Add permissions → Create inline policy**
4. Aller dans l’onglet **JSON**
5. Coller la policy suivante :

```json id="aws-policy"
{
	"Version": "2012-10-17",
	"Statement": [
		{
			"Sid": "AllowReadWriteAllBucket",
			"Effect": "Allow",
			"Action": [
				"s3:GetObject",
				"s3:PutObject",
				"s3:ListBucket"
			],
			"Resource": [
				"arn:aws:s3:::outilquant-bucket",
				"arn:aws:s3:::outilquant-bucket/*"
			]
		}
	]
}
```

6. Sauvegarder la policy

Cette policy donne accès complet en lecture/écriture au bucket utilisé par l’application.

---

## 4. Setup Amazon S3

### Création du bucket

1. Aller dans **S3**
2. Cliquer sur **Create bucket**
3. Nom EXACT :

```text
outilquant-bucket
```

4. Région : **us-east-1**
5. Laisser les autres options par défaut

---

### Structure du bucket

Créer les dossiers suivants à la racine :

* `claude_responses/`
* `concurrents/`
* `documents_justificatifs/`
* `general_data/`
* `micro_payloads/`
* `prices/`
* `quant_metrics/`
* `tsx_tickers/`

Ensuite :

Faire un upload complet des données depuis un backup local du projet (recommandé), afin de recréer l’état initial.

---

## 5. Setup Amazon Cognito

Cognito est utilisé pour gérer l’authentification des utilisateurs.

### Création du User Pool

1. Aller dans **Cognito → User Pools**
2. Cliquer sur **Create user pool**
3. Configuration :

   * Sign-in : email (recommandé)
   * Password policy : standard
   * MFA : optionnel

---

### Création des groupes

Dans le user pool :

Créer 3 groupes :

* `viewer`
* `user`
* `admin`

Ces groupes permettent de gérer les permissions dans l’application.

---

### Création d’un App Client

1. Aller dans **App clients**
2. Créer un client
3. Désactiver le client secret si non nécessaire (ou le garder selon ton implémentation)
4. Noter :

   * `client_id`
   * `client_secret` (si activé)

---

### Configuration du domaine

1. Aller dans **Domain name**
2. Créer un domaine Cognito (ex: `outilquant-auth`)
3. L’URL sera de la forme :

```text
https://outilquant-auth.auth.us-east-1.amazoncognito.com
```

---

### URLs importantes à récupérer

Ces informations doivent être ajoutées dans `secrets.toml` :

* `domain` → domaine Cognito
* `client_id`
* `client_secret`
* `redirect_uri` → URL de ton app Streamlit
* `token_url` :

```text
https://<domain>.auth.us-east-1.amazoncognito.com/oauth2/token
```

---

## 6. Intégration avec Streamlit

Ajouter dans `secrets.toml` :

```toml id="aws-secrets"
AWS_ACCESS_KEY_ID = ""
AWS_SECRET_ACCESS_KEY = "" 
AWS_DEFAULT_REGION = "us-east-1"

[cognito]
domain = ""
client_id = ""
client_secret = ""
redirect_uri = "" 
token_url = ""
```

---

## Résumé

* IAM user → accès API sécurisé
* Policy → accès S3 limité au bucket
* S3 → stockage des données
* Cognito → authentification + gestion des rôles
* Secrets → lien entre AWS et Streamlit

---

Une fois ces étapes complétées, l’application est entièrement reconnectée à AWS et fonctionne comme l’environnement original.

### Détails des informations à récupérer pour `secrets.toml` (AWS + Cognito)

Cette section explique précisément où trouver chaque valeur nécessaire et à quoi elle correspond.

---

## 1. AWS Credentials

Ces informations proviennent de l’utilisateur IAM créé précédemment.

### Où les trouver

Lors de la création de l’utilisateur IAM :

* Aller dans **IAM → Users → [ton user]**
* Onglet **Security credentials**
* Section **Access keys**

Si aucune clé n’existe :

* Cliquer sur **Create access key**
* Choisir **Application running outside AWS**

### Valeurs à récupérer

```toml
AWS_ACCESS_KEY_ID = ""
AWS_SECRET_ACCESS_KEY = ""
AWS_DEFAULT_REGION = "us-east-1"
```

* `AWS_ACCESS_KEY_ID` → identifiant public de la clé
* `AWS_SECRET_ACCESS_KEY` → clé privée associée (visible une seule fois à la création)
* `AWS_DEFAULT_REGION` → toujours `us-east-1` dans ce projet

---

## 2. Cognito – Informations détaillées

Toutes ces informations viennent du **User Pool Cognito**.

---

### `domain`

#### Où le trouver

* Aller dans **Cognito → User Pools**
* Sélectionner ton user pool
* Aller dans **App integration → Domain name**

Tu verras une URL du type :

```text id="dom-ex"
https://outilquant-auth.auth.us-east-1.amazoncognito.com
```

#### Ce que tu mets dans `secrets.toml`

```toml
domain = "https://outilquant-auth.auth.us-east-1.amazoncognito.com"
```

---

### `client_id`

#### Où le trouver

* Dans ton User Pool
* Aller dans **App clients**
* Cliquer sur ton client

Tu verras un champ :

```text id="cid-ex"
Client ID
```

#### À copier :

```toml
client_id = "xxxxxxxxxxxxxxxxxxxx"
```

---

### `client_secret`

#### Où le trouver

Toujours dans **App clients** :

* Si tu as activé le secret à la création → il est visible ici
* Sinon → il n’existe pas

#### À noter

* Si ton code utilise un secret → il faut l’activer
* Sinon → laisser vide

```toml
client_secret = "xxxxxxxxxxxxxxxxxxxx"
```

---

### `redirect_uri`

#### Ce que c’est

URL vers laquelle Cognito redirige après login.

#### Où le configurer

* Aller dans **App client settings**
* Section **Allowed callback URLs**

Ajouter :

```text id="redir-ex"
https://<ton-app>.streamlit.app
```

(et éventuellement en local)

```text id="redir-local"
http://localhost:8501
```

#### À mettre dans secrets

```toml
redirect_uri = "https://<ton-app>.streamlit.app"
```

---

### `token_url`

#### Construction

Ce n’est pas affiché directement, il faut le construire :

```text id="token-ex"
https://<domain>.auth.us-east-1.amazoncognito.com/oauth2/token
```

#### Exemple concret

```toml
token_url = "https://outilquant-auth.auth.us-east-1.amazoncognito.com/oauth2/token"
```

---

## 3. Résumé complet `secrets.toml`

```toml
AWS_ACCESS_KEY_ID = "..."
AWS_SECRET_ACCESS_KEY = "..."
AWS_DEFAULT_REGION = "us-east-1"
ANTHROPIC_API_KEY = "..."

[cognito]
domain = "https://outilquant-auth.auth.us-east-1.amazoncognito.com"
client_id = "..."
client_secret = "..."
redirect_uri = "https://<ton-app>.streamlit.app"
token_url = "https://outilquant-auth.auth.us-east-1.amazoncognito.com/oauth2/token"
```

---

## Points critiques

* `AWS_SECRET_ACCESS_KEY` → visible une seule fois → à sauvegarder immédiatement
* `redirect_uri` → doit matcher EXACTEMENT ce qui est configuré dans Cognito
* `token_url` → toujours construit à partir du domaine
* Toute modification → à répliquer dans Streamlit Cloud

---

## Résultat

Avec ces valeurs correctement renseignées :

* boto3 fonctionne (S3 OK)
* login Cognito fonctionne
* appels API Claude fonctionnent
* app déployée = fully opérationnelle

---

Si une de ces valeurs est incorrecte → l’application casse immédiatement (auth ou data).

