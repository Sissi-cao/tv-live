# 分类直播源自动更新（自用）

本机每日定时任务在北京时间 08:30 运行 `python build_live_list.py --probe`：拉取上游直播源 → 国内直连全量并发测活（只保留能连上的）→ 分类、归一、去重、限额 → 自动提交 `live.txt` / `live.m3u` / `status.json` 到本仓库。

GitHub Actions 仅保留手动触发作备用（海外 runner 测活会误杀国内专属线路，不参与定时更新）。

## 电视端订阅地址

把下面地址填进 TVBox「添加 M3U / TXT 直播源」（国内直连推荐 jsDelivr 镜像，raw 在国内常超时）：

```
https://cdn.jsdelivr.net/gh/Sissi-cao/tv-live@main/live.txt
```

M3U 通用版（带分组和 EPG）：

```
https://cdn.jsdelivr.net/gh/Sissi-cao/tv-live@main/live.m3u
```

备用加速线路：

```
https://ghproxy.net/https://raw.githubusercontent.com/Sissi-cao/tv-live/main/live.txt
```

EPG 节目单：`https://epg.erw.cc/all.xml`

## 首次部署（在有 Git 的电脑上）

1. 在 GitHub 新建一个 **Public** 空仓库（不要勾 README / License）。
2. 在本目录执行：

```bash
git init
git add .
git commit -m "init"
git branch -M main
git remote add origin https://github.com/<你的GitHub用户名>/<仓库名>.git
git push -u origin main
```

3. 打开仓库「Actions」标签，允许运行 workflow，点「Run workflow」手动跑一次。
4. 之后每天自动更新；电视端每次打开直播页会自动拉取最新版本，无需重新导入。

## 本地手动刷新

```bash
python build_live_list.py          # 快速分类（与 Actions 一致）
python build_live_list.py --probe  # 额外全量并发测活，只保留能连上的
```

## 分类

央视高清 / 央视数字 / 卫视高清 / 电影 / 体育 / 新闻财经 / 少儿动漫 / 纪录科教 / 音乐综艺 / 地方台 / 中国台湾 / 中国香港 / 中国澳门 / 日本 / 国外-韩国 / 国外-欧美 / 其他

> 仅供本人自用，请勿转发订阅地址。所有内容来自公开直播源，请确保使用方式合法合规。
