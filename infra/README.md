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
export PATH="$PWD/bin:$PATH"   # обгортка multipass для сумісності провайдера з Multipass >= 1.16 (див. нижче)
terraform init          # завантажує провайдери larstobi/multipass, hashicorp/local
terraform fmt -check
terraform validate
terraform plan -out=tfplan
terraform apply tfplan  # ВМ loghub-vm + cloud-init (deploy, SSH-ключ, ufw 22/80/443) + ../ansible/inventory.ini
terraform output        # vm_ip, ssh_command
```

> **Сумісність.** Multipass 1.16+ друкує `Launched: loghub-vm in zone1`; провайдер `larstobi/multipass` 1.4.3
> бере весь хвіст за ім'я ВМ і падає на `multipass info "loghub-vm in zone1"` (ВМ при цьому створюється, але не
> потрапляє в state). `bin/multipass` прибирає ` in <zone>` із виводу `launch`, решту команд передає без змін.
> macOS 15: застосунок, з якого запускаються `terraform`/`ansible`, потребує дозволу «Локальна мережа», інакше SSH
> до ВМ дає `No route to host`.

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
