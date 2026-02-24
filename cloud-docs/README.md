# Requirements on VM
## VM type
```
c4a-highmem-8-lssd
```
## Git
```bash
sudo apt install git-all
```
## Export SSH keys
Check for existing keys
```bash
ls -al ~/.ssh
```
- Key files will be (id_rsa and id_rsa.pub) or (id_ed25519 and id_ed25519.pub)

If not present
```bash
ssh-keygen -t ed25519 -C "dakshinamurthy13@gmail.com"
```
- It should be in default location

COpy keys
```bash
cat ~/.ssh/id_ed25519.pub
```
## Add SSH key as deploy key
1. Log in to GitHub

2. Go to repo setting

3. Go to Security -> Deploy key

4. Click New SSH key
Add:
```

Title → e.g., "Ubuntu Server"

Key → paste your copied public key

Click Add SSH key
```
Test connection
```bash
ssh -T git@github.com
```
![alt text](image.png)

## Installing python dependencies
Install miniconda
```bash
wget https://repo.anaconda.com/miniconda/Miniconda3-latest-Linux-x86_64.sh
```
Run installation script
```bash
bash Miniconda3-latest-Linux-x86_64.sh
```
Create env
```bash
cd ttdscw3/protein-search-backend
conda env create -f environment.yml
conda activate ttds-cw3
```
## Starting backend
Copy env
```bash
cp .env.example .env
```
Edit env
```
cat > .env
```
Paste contents and ctrl+D

Create credentials file
```bash
mkdir credentials
cat > credentials/gcp-service-account.json
```

Start server
```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --workers 4
```

## Allow ingress
1. Select VM -> More -> View network details

2. Lands in VPC Network

3. Click Firewall

4. Click Create Firewall Rule

| Field             | Value                     |
| ----------------- | ------------------------- |
| Name              | allow-api                 |
| Targets           | All instances in network  |
| Source IPv4       | 0.0.0.0/0                 |
| Protocols & Ports | TCP → 8000 (or your port) |

Test connection
```bash
http://35.234.154.60:8080/docs
```
## Backend https connection
### Install cloudflare
```bash
curl -L https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64.deb -o cloudflared.deb
sudo dpkg -i cloudflared.deb
```
### Create tunnel
```bash
nohup cloudflared tunnel --url http://0.0.0.0:8000 > tunnel.log 2>&1 &
```
### Update frontend .env:
```
VITE_API_BASE_URL=https://api.yourdomain.tk:8000
```
## Copying metadata files
```bash
cd ttdscw3/rust/
mkdir index_1
gcloud storage cp gs://tpadf_metadata_1/index_1/* .
```
Incase of large index copy to separate SSDs.

# Install rust
```bash
curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh
```
```bash
sudo apt install build-essential libssl-dev pkg-config
```
```bash
cargo run --release
```
! If neccessary then set_index to the full path of the index folder.
