# Розгортання інфраструктури з нуля (ЛР4, [ADR-0010](../docs/adr/0010-terraform-ansible-split.md))

Потрібно на машині інженера: Multipass, Terraform ≥ 1.6, Ansible ≥ 2.16.

```bash
brew install --cask multipass            # потребує пароля адміністратора
brew install hashicorp/tap/terraform ansible
ssh-keygen -t ed25519 -N "" -C loghub-deploy -f ~/.ssh/loghub_ed25519
```

## 1. Terraform — ВМ і периметр

```bash
cd infra/terraform
terraform init          # завантажує провайдери larstobi/multipass, hashicorp/local
terraform fmt -check
terraform validate
terraform plan -out=tfplan
terraform apply tfplan  # ВМ loghub-vm + cloud-init (deploy, SSH-ключ, ufw 22/80/443) + ../ansible/inventory.ini
terraform output        # vm_ip, ssh_command
```

## 2. Ansible — конфігурація сервера

```bash
cd ../ansible
ansible-galaxy collection install -r requirements.yml
ansible-playbook site.yml      # перший запуск: changed > 0
ansible-playbook site.yml      # повторний запуск: changed=0 (ідемпотентність)
```

## 3. Знищення

```bash
cd ../terraform && terraform destroy
```

`terraform.tfstate`, `terraform.tfvars`, `.terraform/`, згенеровані `cloud-init.yaml` та `inventory.ini` не комітяться (`.gitignore`).
