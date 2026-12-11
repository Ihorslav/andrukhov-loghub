variable "vm_name" {
  description = "Ім'я віртуальної машини Multipass"
  type        = string
  default     = "loghub-vm"
}

variable "image" {
  description = "Образ Ubuntu (LTS)"
  type        = string
  default     = "24.04"
}

variable "cpus" {
  description = "Кількість vCPU (NFR-06 вимірювалась на 2 vCPU)"
  type        = number
  default     = 2

  validation {
    condition     = var.cpus >= 2
    error_message = "Для платформи потрібно щонайменше 2 vCPU."
  }
}

variable "memory" {
  description = "Обсяг RAM"
  type        = string
  default     = "4G"
}

variable "disk" {
  description = "Розмір диска (логи 14 днів × запас 1,5)"
  type        = string
  default     = "20G"
}

variable "admin_user" {
  description = "Користувач для Ansible і CD (доступ лише за SSH-ключем)"
  type        = string
  default     = "deploy"
}

variable "ssh_public_key_path" {
  description = "Публічний SSH-ключ, що додається користувачу admin_user"
  type        = string
  default     = "~/.ssh/loghub_ed25519.pub"
}

variable "ssh_private_key_path" {
  description = "Приватний ключ (лише шлях — записується в інвентар Ansible)"
  type        = string
  default     = "~/.ssh/loghub_ed25519"
}

variable "allowed_tcp_ports" {
  description = "Вхідні TCP-порти, відкриті на файрволі ВМ (принцип найменших привілеїв)"
  type        = list(number)
  default     = [22, 80, 443]
}
