# Per-host bastion env (anton cluster access from secondary machines)
switch $hostname
    case betty
        set -gx KUBECONFIG $HOME/anton/kubeconfig
        set -gx TALOSCONFIG $HOME/anton/talos/clusterconfig/talosconfig
        set -gx SOPS_AGE_KEY_FILE $HOME/anton/age.key
end

# Computers
alias t 'ssh wcygan@betty -t "zellij attach main || zellij -s main"'
alias m1 'ssh wcygan@betty'
alias zt 'ssh wcygan@betty -t "zellij attach main || zellij -s main"'
alias zd 'ssh wcygan@betty -t "zellij attach dev || zellij -s dev --layout dev"'
command -q tailscale; and alias ts 'tailscale status'
command -q talosctl; and alias td 'talosctl dashboard'
