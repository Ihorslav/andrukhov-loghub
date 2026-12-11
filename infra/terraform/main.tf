# Інфраструктурний шар LogHub: одна ВМ Multipass з базовим захистом.
# Terraform створює й знищує ресурс та задає «периметр» (користувач, ключ, файрвол);
# програмне забезпечення всередині налаштовує Ansible (infra/ansible, ADR-0010).

locals {
  ssh_public_key = trimspace(file(pathexpand(var.ssh_public_key_path)))
}

# cloud-init — аналог «security group» для локальної ВМ: SSH лише за ключем,
# ufw: deny incoming за замовчуванням, дозволені тільки var.allowed_tcp_ports.
resource "local_file" "cloud_init" {
  filename        = "${path.module}/.generated/cloud-init.yaml"
  file_permission = "0600"
  content = templatefile("${path.module}/templates/cloud-init.yaml.tftpl", {
    admin_user     = var.admin_user
    ssh_public_key = local.ssh_public_key
    allowed_ports  = var.allowed_tcp_ports
  })
}

resource "multipass_instance" "loghub" {
  name           = var.vm_name
  image          = var.image
  cpus           = var.cpus
  memory         = var.memory
  disk           = var.disk
  cloudinit_file = local_file.cloud_init.filename

  # Провайдер знає лише шлях до файлу cloud-init, а не вміст: без цього зміна шаблону
  # не перестворила б ВМ (cloud-init виконується лише при першому завантаженні)
  lifecycle {
    replace_triggered_by = [local_file.cloud_init]
  }
}

# Інвентар Ansible генерується з фактичної IP-адреси ВМ — без ручного копіювання
resource "local_file" "ansible_inventory" {
  filename        = "${path.module}/../ansible/inventory.ini"
  file_permission = "0644"
  content = templatefile("${path.module}/templates/inventory.ini.tftpl", {
    host        = multipass_instance.loghub.ipv4
    user        = var.admin_user
    private_key = var.ssh_private_key_path
  })
}
