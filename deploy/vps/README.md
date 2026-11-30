# 心迹方案 A 部署

沿用现有 Caddy 和防火墙。VPS 应用和 GPU 转发端口仅监听回环。公网 Caddy 使用 443/tcp，GPU 节点仅连接 7000/tcp。防火墙禁止对公网放行 8000/tcp、8080/tcp 和 12393/tcp。

## VPS 应用

1. 将部署包解压至 /opt/xinji，确保专用非 root 用户 xinji 可读取部署文件和写入运行目录。
2. 复制 config_templates/conf.prod.example.yaml 为 conf.prod.yaml。在权限为 0600 的 /opt/xinji/.env 中填写 LOCAL_ORPO_API_KEY、DEEPSEEK_API_KEY 和 FRP_TOKEN。ORPO 密钥与 Windows 服务一致。FRP token 使用高熵十六进制字符串。
3. 运行 sudo -u xinji bash /opt/xinji/deploy/vps/setup_venv.sh。在 /opt/xinji 执行 sudo -u xinji .venv/bin/python scripts/check_prod_config.py。
4. 将 deploy/vps/xinji.service 安装到 /etc/systemd/system/，运行 sudo systemctl daemon-reload 和 sudo systemctl enable --now xinji.service。
5. 在 xinji 的 crontab 中加入 15 3 * * * /opt/xinji/deploy/vps/backup_and_cleanup.sh。备份存放于 /opt/xinji/backups，以 UTC 标记时间。

## GPU 转发

在 VPS 将 frps 安装至 /usr/local/bin/frps，将 frps.toml.example 复制为 /etc/frp/frps.toml。配置需要一张 SAN 含 DNS:xinji202611.cc 的 FRP 服务端证书。可用专用自签证书并在 Windows 固定信任，或用自己的 CA 签发。证书和私钥路径分别为 /etc/frp/tls/server.crt 和 /etc/frp/tls/server.key，私钥只允许服务用户及管理员读取。Windows 只接收自签证书或 CA 证书公钥。

安装 frps.service 到 /etc/systemd/system/，执行 sudo systemctl daemon-reload 和 sudo systemctl enable --now frps.service。通过 ss -ltn 验证转发端口在客户端健康后出现在 VPS 的 127.0.0.1。

在 Windows 将同一 FRP_TOKEN 注入当前 PowerShell 会话，将 FRP_TRUSTED_CA_FILE 设为可信证书的绝对路径，并将 frpc.exe 放入 PATH 或通过 -FrpcExecutable 指定。运行 deploy/local/start_local_gpu_node.ps1 -BreezeExecutable <breeze-server.exe> -BreezeModel <breeze.gguf>。脚本复用已就绪服务，必要时按顺序启动 ORPO 与 Breeze，最后在当前终端运行 frpc。按 Ctrl+C 断开隧道，下一轮对话按各账号授权决定是否使用云端兜底。
