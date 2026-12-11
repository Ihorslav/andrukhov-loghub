output "vm_ip" {
  description = "IPv4-адреса ВМ"
  value       = multipass_instance.loghub.ipv4
}

output "ssh_command" {
  description = "Підключення до ВМ"
  value       = "ssh -i ${var.ssh_private_key_path} ${var.admin_user}@${multipass_instance.loghub.ipv4}"
}

output "ansible_inventory" {
  description = "Згенерований інвентар Ansible"
  value       = local_file.ansible_inventory.filename
}

output "open_ports" {
  description = "Порти, відкриті на файрволі"
  value       = var.allowed_tcp_ports
}
