# 微信多开管理工具

一个面向 macOS 的微信多开终端菜单工具。打开终端运行脚本，根据菜单选择账号、创建副本、启动账号、重建副本、删除副本即可，操作简单直观。

![终端菜单截图](docs/menu-screenshot.svg)

## 特点

- 纯本地脚本，无第三方依赖。
- 使用官方微信 App 作为来源，不修改微信二进制代码。
- 不读取聊天记录，不解析账号内容，不上传任何隐私数据。
- 每个副本使用独立 Bundle ID，登录状态和本地数据目录互相隔离。
- 交互式菜单会明确显示当前账号，避免多账号误操作。
- 删除副本前需要确认，可选择保留数据或先备份数据目录。

> 说明：本工具只做本机自动化管理，不破解、不注入、不修改微信程序代码。使用时仍请遵守微信和 macOS 的相关使用条款。

## 适用场景

- 工作号、生活号同时在线。
- 多个微信账号分开管理。
- 微信升级后快速重建多开副本。
- 保留不同账号独立的数据目录和操作历史。

## 安装

克隆仓库：

```bash
git clone https://github.com/topgptus/multi-wechat.git
cd multi-wechat
chmod +x wechat_multi_open.py
```

## 使用方式

直接运行脚本进入菜单：

```bash
./wechat_multi_open.py
```

菜单示例：

```text
微信多开管理工具
当前账号：未选择
1) 选择当前账号
2) 查看全部账号 / 切换账号
3) 创建新账号实例
4) 启动当前账号（未选择时会先让你选）
5) 重建当前账号应用（仅副本）
6) 重命名当前账号（仅副本）
7) 删除当前账号实例（仅副本）
8) 启动全部副本
9) 查看操作历史
10) 环境诊断
0) 退出
```

第一次使用建议先运行“环境诊断”，确认本机微信路径、版本、签名工具和权限状态正常。

## 快速开始

创建第二个微信账号实例：

```bash
./wechat_multi_open.py create --index 2 --name 工作号
```

启动第二个账号：

```bash
./wechat_multi_open.py launch --index 2
```

进入菜单操作：

```bash
./wechat_multi_open.py
```

选择 `2) 查看全部账号 / 切换账号`，输入账号编号即可切换当前账号。

## 命令行模式

除了菜单，也支持直接使用命令：

```bash
./wechat_multi_open.py doctor
./wechat_multi_open.py list
./wechat_multi_open.py create --index 2 --name 工作号
./wechat_multi_open.py rebuild --index 2
./wechat_multi_open.py launch --index 2
./wechat_multi_open.py launch-all
./wechat_multi_open.py rename --index 2 --name 生活号
./wechat_multi_open.py history
./wechat_multi_open.py delete --index 2
```

删除前备份数据目录：

```bash
./wechat_multi_open.py delete --index 2 --backup-data
```

删除副本并同时删除数据目录：

```bash
./wechat_multi_open.py delete --index 2 --backup-data --delete-data
```

## 账号和数据目录

账号编号规则：

- `#1` 是原版主号：`/Applications/WeChat.app`
- `#2` 是第一个多开副本：`/Applications/WeChat2.app`
- `#3` 是第二个多开副本：`/Applications/WeChat3.app`

每个副本会使用独立 Bundle ID 和独立数据目录：

```text
主号:   ~/Library/Containers/com.tencent.xinWeChat
工作号: ~/Library/Containers/com.tencent.xinWeChat2
生活号: ~/Library/Containers/com.tencent.xinWeChat3
```

工具自身的配置和操作历史保存在：

```text
~/.wechat-multi-open/config.json
~/.wechat-multi-open/history.jsonl
~/.wechat-multi-open/backups/
```

## 微信升级后

微信升级后，副本可能需要重建。重建只替换应用副本，默认保留对应账号的数据目录：

```bash
./wechat_multi_open.py rebuild --index 2
```

也可以在菜单中选择当前账号后执行“重建当前账号应用”。

## 安全说明

本工具的核心逻辑是：

1. 复制官方微信 App。
2. 修改副本 App 的 Bundle ID。
3. 对副本进行本地重新签名。
4. 通过 macOS 沙盒机制获得独立数据目录。

它不会：

- 修改官方微信 App 本体。
- 修改微信二进制代码。
- 读取或上传聊天记录。
- 解析微信账号、联系人或消息数据库。
- 向任何服务器发送数据。

因此它更接近“本机应用副本管理脚本”，不是插件、注入器或聊天数据工具。

## 系统要求

- macOS
- 已安装 `/Applications/WeChat.app`
- Python 3
- 系统自带 `codesign`、`xattr`、`PlistBuddy`

## 免责声明

本项目用于本机账号管理和学习交流。请在遵守微信及 macOS 相关条款的前提下使用。由于微信和 macOS 版本会变化，未来版本可能需要调整脚本逻辑。

