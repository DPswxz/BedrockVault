const MESSAGES = {
  "基岩版市场与 Add-On 库": ["Bedrock Marketplace", "統合版マーケットプレイス"],
  "浏览导航": ["Browse", "メニュー"],
  "人气榜": ["Popular", "人気ランキング"],
  "最近更新": ["Recently updated", "最近のアップデート"],
  "全部市场": ["Marketplace", "マーケットプレイス"],
  "创作者": ["Creators", "クリエイター"],
  "打折监控": ["Deals", "セール"],
  "更新记录": ["Updates", "更新履歴"],
  "我的库存": ["My library", "マイライブラリ"],
  "个人主页": ["Profile", "プロフィール"],
  "登录微软账号": ["Sign in with Microsoft", "Microsoft でサインイン"],
  "搜索": ["Search", "検索"],
  "搜索全市场商品或作者": ["Search items or creators", "商品やクリエイターを検索"],
  "世界": ["Worlds", "ワールド"],
  "混搭": ["Mash-ups", "マッシュアップ"],
  "材质": ["Textures", "テクスチャ"],
  "皮肤": ["Skins", "スキン"],
  "全部": ["All", "すべて"],
  "AddOn": ["Add-ons", "アドオン"],
  "仅看付费": ["Paid only", "有料のみ"],
  "仅看已拥有": ["Owned", "入手済み"],
  "仅看未拥有": ["Not owned", "未入手"],
  "评价数量最多": ["Most ratings", "評価の多い順"],
  "更新或上架": ["Updated or released", "更新・公開が新しい順"],
  "资料更新优先": ["Metadata updated", "掲載情報の更新が新しい順"],
  "折扣幅度最大": ["Biggest discount", "割引率が高い順"],
  "价格从低到高": ["Lowest price", "価格の安い順"],
  "价格从高到低": ["Highest price", "価格の高い順"],
  "评分最高": ["Top rated", "評価が高い順"],
  "最新上架": ["Newest", "新着順"],
  "返回": ["Back", "戻る"],
  "当前为示例预览数据 — 登录微软账号后将自动同步你的真实基岩版 Add-On 库存与全站热销榜。": ["Preview data. Sign in with Microsoft to sync your library and the marketplace charts.", "サンプルデータを表示しています。Microsoft アカウントでサインインすると、ライブラリとランキングを同期できます。"],
  "← 创作者目录": ["← All creators", "← クリエイター一覧"],
  "创作者官网": ["Creator website", "公式サイト"],
  "全局历史更新与价格变动日志": ["Updates and price history", "更新・価格変更の履歴"],
  "仅看我拥有的": ["Owned only", "入手済み"],
  "全部动态": ["All activity", "すべて"],
  "资源包更新": ["Content update", "アップデート"],
  "开启打折": ["Sale started", "セール開始"],
  "价格下调": ["Price drop", "値下げ"],
  "登录微软账号（Xbox Live / PlayFab）": ["Microsoft sign-in (Xbox Live / PlayFab)", "Microsoft でサインイン"],
  "微软官方设备码安全授权，令牌仅保存在本机 SQLite": ["Sign in using a Microsoft device code. Tokens are stored in SQLite on the host.", "Microsoft のデバイスコードで認証します。認証情報はサーバーに保存されます。"],
  "更新": ["Updated", "更新"],
  "上架": ["Released", "公開"],
  "免费": ["Free", "無料"],
  "折扣结束": ["Sale ended", "セール終了"],
  "价格上调": ["Price increase", "値上げ"],
  "包版本": ["Pack version", "パックのバージョン"],
  "作者暂未提供本次更新的详细说明。": ["The creator has not provided release notes for this update.", "このアップデートの詳細は公開されていません。"],
  "请求失败": ["Request failed", "リクエストに失敗しました"],
  "商品详情": ["Item details", "商品情報"],
  "搜索「{0}」": ["Search “{0}”", "「{0}」の検索結果"],
  "第 {0} 页": ["Page {0}", "{0}ページ"],
  "共 {0} 位 · 有官网优先，组内按累计评价数排序": ["{0} creators · Websites first, then by rating count", "全{0}組（公式サイトありを優先・評価数順）"],
  "官网": ["Website", "公式サイト"],
  "评分": ["Rating", "評価"],
  "没有找到匹配的创作者。": ["No matching creators.", "条件に合うクリエイターが見つかりません。"],
  "暂无创作者。": ["No creators yet.", "表示できるクリエイターがいません。"],
  "加载创作者失败：": ["Could not load creators. ", "クリエイター一覧を読み込めませんでした。"],
  "重试": ["Retry", "再試行"],
  "已登录": ["Signed in", "サインイン済み"],
  "退出": ["Sign out", "サインアウト"],
  "暂时无法获取账号状态。": ["Account status is unavailable.", "アカウントの状態を取得できません。"],
  "搜索创作者…": ["Search creators…", "クリエイターを検索…"],
  "搜索创作者": ["Search creators", "クリエイターを検索"],
  "模组 / 作者": ["Item / Creator", "商品 / クリエイター"],
  "分类": ["Category", "カテゴリ"],
  "更新 / 上架": ["Updated / Released", "更新日・公開日"],
  "最后更新": ["Last updated", "最終更新日"],
  "价格": ["Price", "価格"],
  "状态": ["Status", "ステータス"],
  "搜索结果": ["Search results", "検索結果"],
  "全部市场目录": ["Marketplace", "マーケットプレイス"],
  "打折监控榜": ["Deals", "セール一覧"],
  "我的已购库存与 Add-On": ["My library", "マイライブラリ"],
  "市场库": ["Marketplace", "マーケットプレイス"],
  "登录后即可查看已拥有的商品。": ["Sign in to see your items.", "入手済みのコンテンツを見るには、サインインしてください。"],
  "人气榜正在同步，请稍后再试。": ["The popular chart is syncing. Try again shortly.", "ランキングを同期中です。しばらくしてからお試しください。"],
  "没有符合条件的条目，请尝试切换分类或调整筛选。": ["No matches. Try another category or filter.", "該当する商品がありません。カテゴリやフィルターを変更してください。"],
  "已拥有": ["Owned", "入手済み"],
  "商品刷新失败，请稍后再试。": ["Could not refresh items. Please try again.", "一覧を更新できませんでした。しばらくしてからお試しください。"],
  "商品加载超时，请重试。": ["Loading timed out. Please try again.", "読み込みに時間がかかっています。もう一度お試しください。"],
  "加载失败：": ["Could not load. ", "読み込めませんでした。"],
  "该模组暂无更多预览截图": ["No more previews available.", "これ以上のプレビュー画像はありません。"],
  "上一页": ["Previous", "前へ"],
  "下一页": ["Next", "次へ"],
  "官方玩法指南": ["Official guide", "公式ガイド"],
  "官方 FAQ": ["Official FAQ", "よくある質問"],
  "社区 Wiki": ["Community Wiki", "コミュニティ Wiki"],
  "社区玩法指南": ["Community guide", "コミュニティガイド"],
  "前往官方市场购买": ["Buy on Marketplace", "マーケットプレイスで購入"],
  "在官方市场查看": ["View on Marketplace", "マーケットプレイスで見る"],
  "作者暂未在 PlayFab 填写官方 Changelog 文字。": ["The creator has not published a changelog on PlayFab.", "PlayFab に変更履歴は掲載されていません。"],
  "更新日期：": ["Updated ", "更新日："],
  "采集检测：": ["Detected ", "確認日時："],
  "PANORAMA 全景图预览": ["Panorama", "パノラマ"],
  "查看原图": ["Original image", "元画像を見る"],
  "详情": ["Details", "詳細"],
  "最低支持版本": ["Minimum version", "最低対応バージョン"],
  "上架日期": ["Release date", "公開日"],
  "内容更新": ["Content updated", "コンテンツ更新日"],
  "史低": ["All-time low", "過去最安値"],
  "Minecoins 价格变动历史": ["Price history in Minecoins", "価格の推移（マインコイン）"],
  "历史更新记录": ["Update history", "過去の更新"],
  "加载详情失败：": ["Could not load details. ", "詳細を読み込めませんでした。"],
  "暂无价格历史点": ["No price history yet", "価格の記録はまだありません"],
  "登录后可查看 Xbox 资料、Minecraft 成就和已购内容。": ["Sign in to see your Xbox profile, Minecraft achievements and purchases.", "サインインすると、Xbox プロフィールや Minecraft の実績、入手済みのコンテンツを確認できます。"],
  "Xbox 资料刷新失败。": ["Could not refresh your Xbox profile. ", "Xbox プロフィールを更新できませんでした。"],
  "已购库刷新失败。": ["Could not refresh your library. ", "ライブラリを更新できませんでした。"],
  "正在显示上次保存的数据。": ["Showing saved data.", "保存済みのデータを表示しています。"],
  "个人资料和已购库已刷新": ["Profile and library updated", "プロフィールとライブラリを更新しました"],
  "微软登录会话已结束。": ["Your Microsoft session has expired.", "サインインの有効期限が切れました。もう一度サインインしてください。"],
  "暂时无法刷新，正在显示上次保存的资料。": ["Refresh failed. Showing your saved profile.", "更新できませんでした。保存済みのプロフィールを表示しています。"],
  "挖掘方块总数": ["Blocks broken", "壊したブロック数"],
  "击杀生物总数": ["Mobs defeated", "倒したモブの数"],
  "累计移动距离": ["Distance traveled", "移動距離"],
  "累计游玩时长": ["Time played", "プレイ時間"],
  "平台未知": ["Unknown platform", "プラットフォーム不明"],
  "暂未拉取到 Minecraft 平台游玩记录": ["No Minecraft play history yet", "Minecraft のプレイ履歴はまだありません"],
  "暂无已购模组记录": ["No purchases yet", "購入履歴はまだありません"],
  "Xbox 资料更新于": ["Xbox profile updated", "Xbox プロフィールの最終更新"],
  "刷新资料和库存": ["Refresh profile and library", "プロフィールとライブラリを更新"],
  "Xbox 玩家": ["Xbox player", "Xbox プレイヤー"],
  "账号标识": ["Account IDs", "アカウント ID"],
  "Xbox 总玩家分数": ["Xbox Gamerscore", "ゲーマースコア"],
  "Minecoins 余额": ["Minecoin balance", "マインコイン残高"],
  "已购资产库估值": ["Library value", "ライブラリの推定価格"],
  "Minecraft 累计游玩": ["Minecraft playtime", "Minecraft のプレイ時間"],
  "来自 Xbox Live 统计": ["From Xbox Live", "Xbox Live の統計"],
  "Minecraft 成就": ["Minecraft achievements", "Minecraft の実績"],
  "已购内容": ["Purchases", "入手済みコンテンツ"],
  "查看全部": ["View all", "すべて見る"],
  "暂无符合条件的更新记录。": ["No matching updates.", "該当する更新はありません。"],
  "检测：": ["Detected ", "記録："],
  "修改：": ["Modified ", "変更日："],
  "点击下方按钮生成微软官方设备码，完成 Xbox Live 与 PlayFab (20CA2) 授权。": ["Generate a Microsoft device code to authorize Xbox Live and PlayFab (20CA2).", "Microsoft アカウントでサインインするためのコードを取得します。"],
  "生成微软登录设备码": ["Get device code", "コードを取得"],
  "第 1 步：复制下方 8 位设备码": ["1. Copy the device code below.", "1. 下のコードをコピーしてください。"],
  "复制设备码": ["Copy code", "コードをコピー"],
  "已复制设备码": ["Code copied", "コードをコピーしました"],
  "打开微软验证页面": ["Open Microsoft verification", "Microsoft の認証ページを開く"],
  "第 2 步：在微软页面输入设备码并登录，本页正在自动等待授权完成...": ["2. Enter the code on the Microsoft page and sign in. Waiting for approval…", "2. Microsoft のページでコードを入力し、サインインしてください。認証が完了すると、この画面が自動で切り替わります。"],
  "欢迎 {0}！正在同步你的 Add-On 与市场数据": ["Welcome, {0}! Syncing your add-ons and marketplace data.", "{0} さん、ようこそ。ライブラリとマーケットプレイスを同期しています。"],
  "设备码已过期或被取消，请重新生成。": ["Code expired or canceled. Request another code.", "コードの有効期限が切れたか、認証が取り消されました。新しいコードを取得してください。"],
  "连接暂时中断，正在自动重试，请保留此页面。": ["Reconnecting. Keep this page open.", "再接続しています。このページを開いたままにしてください。"],
  "设备码已过期，请重新生成。": ["Code expired. Request another code.", "コードの有効期限が切れました。新しいコードを取得してください。"],
  "授权失败：": ["Authorization failed. ", "認証に失敗しました。"],
  "获取设备码失败：": ["Could not get a device code. ", "コードを取得できませんでした。"],
  "确定要退出此浏览器的微软账号吗？": ["Sign out of Microsoft in this browser?", "このブラウザーで BedrockVault からサインアウトしますか？"],
  "内容分类": ["Content categories", "コンテンツのカテゴリ"],
  "商品排序": ["Sort items", "並べ替え"],
  "商品筛选": ["Filter items", "絞り込み"],
  "成就进度": ["Achievement progress", "実績の進捗"],
  "浏览路径": ["Navigation history", "閲覧履歴"],
  "筛选与视图": ["Filters and view", "絞り込みと表示"],
  "搜索模组名或更新内容...": ["Search items or updates…", "商品名や更新内容を検索…"],
  "上一张预览": ["Previous preview", "前の画像"],
  "下一张预览": ["Next preview", "次の画像"],
  "列表视图": ["List view", "リスト表示"],
  "向右滑动": ["Scroll right", "右にスクロール"],
  "向左滑动": ["Scroll left", "左にスクロール"],
  "大图网格": ["Grid view", "グリッド表示"],
  "按作品评价数量加权": ["Weighted by number of ratings", "作品ごとの評価件数に応じた平均"],
  "收缩/展开侧边栏": ["Toggle sidebar", "サイドバーの切り替え"],
  "查看个人主页与游戏数据": ["View profile and game stats", "プロフィールとプレイ統計を見る"],
  "退出微软账号": ["Sign out of Microsoft", "サインアウト"],
  "语言": ["Language", "言語"],
  "SCREENSHOTS": ["Screenshots", "スクリーンショット"],
  "Changelog": ["Changelog", "今回の更新内容"],
  "无法保存语言偏好，请允许本站使用本地存储。": ["Allow local storage to save your language preference.", "言語設定を保存するにはローカルストレージを許可してください。"],
  "Item not found": ["Item not found", "商品が見つかりません"],
  "请在本浏览器重新生成微软设备码。": ["Generate a new Microsoft device code in this browser.", "このブラウザーで新しいコードを取得してください。"],
  "会话已结束，请重新登录微软账号。": ["Your session ended. Sign in with Microsoft again.", "セッションが終了しました。Microsoft アカウントで再度サインインしてください。"],
  "请先登录微软账号以查看个人资料与 Minecraft 游戏数据。": ["Sign in with Microsoft to view your profile and Minecraft stats.", "プロフィールと Minecraft の統計情報を表示するには Microsoft アカウントでサインインしてください。"],
  "暂时无法获取 Xbox 资料，请稍后重试。": ["Couldn’t get the Xbox profile. Try again later.", "Xbox プロフィールを取得できませんでした。しばらくしてから再試行してください。"],
  "请先登录微软账号。": ["Sign in with Microsoft first.", "先に Microsoft アカウントでサインインしてください。"],
  "完整预览": ["Full-size preview", "拡大プレビュー"],
  "关闭预览": ["Close preview", "プレビューを閉じる"],
  "关闭登录窗口": ["Close sign-in dialog", "サインイン画面を閉じる"],
  "创作者目录": ["Creator directory", "クリエイター一覧"],
  "BedrockVault · 基岩版市场与 Add-On 库": ["BedrockVault · Bedrock Marketplace & Add-On Library", "BedrockVault · 統合版マーケットプレイスとアドオンライブラリ"],
  "其他": ["Other", "その他"],
  "Minecraft Store": ["Minecraft Marketplace", "Minecraft マーケットプレイス"],
  "官方 Wiki": ["Official Wiki", "公式 Wiki"],
  "成就 {0} 项": ["{0} achievements", "実績{0}件"],
  "重新获取代码": ["Get a new code", "新しいコードを取得"],
  "评分 {0}": ["Rating {0}", "評価 {0}"],
  "金币": ["Minecoins", "マインコイン"],
  "自动": ["Auto", "ブラウザーに合わせる"],
  "{0} 件作品": ["{0} items", "{0}作品"],
  "{0} 条记录": ["{0} records", "{0}件"],
  "{0} 项市场商品": ["{0} marketplace items", "{0}件のコンテンツ"],
  "{0} Ratings": ["{0} ratings", "評価{0}件"],
  "{0} 成就": ["{0} achievements", "実績{0}件"],
  "{0} 官网": ["{0} official website", "{0}の公式サイト"],
  "{0} MC": ["{0} MC", "{0} マインコイン"],
  "Minecoins": ["Minecoins", "マインコイン"],
  "更新于 {0}": ["Updated {0}", "更新日：{0}"],
  "{0} 小时": ["{0} hr", "{0}時間"],
  "{0} 分钟": ["{0} min", "{0}分"],
  "暂无历史记录。后续内容与价格变动将在这里显示。": ["No history yet. Content and price changes will appear here.", "履歴はまだありません。コンテンツの更新や価格の変更があると、ここに表示されます。"],
};

const languageKey = "bedrockvault.language";
const locales = { zh: "zh-CN", en: "en-US", ja: "ja-JP" };
const languageSelect = document.getElementById("languageSelect");
let preference = "";
try { preference = localStorage.getItem(languageKey) || ""; } catch {}
if (!Object.values(locales).includes(preference)) preference = "";
const uiLocale = preference || [...(navigator.languages || []), navigator.language]
  .map(tag => locales[tag?.toLowerCase().split("-")[0]])
  .find(Boolean) || locales.en;
document.documentElement.lang = uiLocale;

function tr(key, value) {
  const text = uiLocale === locales.zh ? key : MESSAGES[key]?.[uiLocale === locales.en ? 0 : 1] ?? key;
  return value === undefined ? text : text.replace("{0}", () => String(value));
}

function withUnit(value, unit) {
  return tr(`{0} ${unit}`, value);
}

function productTitle(item) {
  return item.titles?.[uiLocale] || item.title || item.item_title;
}

function localizedPrice(summary) {
  if (!summary || uiLocale === locales.zh) return summary;
  return summary.replace(/^(开启打折|价格下调|价格上调|折扣结束)(?:，恢复原价)?( -\d+%)?：/,
    (_, key, discount) => tr(key) + (discount || "") + " · ").replace(/Minecoins$/, tr("Minecoins"));
}

function localizedError(message) {
  if (!message || uiLocale === locales.zh) return message;
  if (typeof message !== "string") return "";
  if (Object.hasOwn(MESSAGES, message)) return tr(message);
  if (message.includes("会话")) return tr("微软登录会话已结束。");
  return /[\u4e00-\u9fff]/.test(message) ? "" : message;
}

// Translate only the initial interface. User text and catalog entries are rendered separately.
function translateShell() {
  for (const element of document.querySelectorAll("[data-i18n]")) {
    element.textContent = tr(element.textContent.trim());
  }
  for (const element of document.querySelectorAll("[data-i18n-attrs]")) {
    for (const attr of element.dataset.i18nAttrs.split(" ")) {
      element.setAttribute(attr, tr(element.getAttribute(attr)));
    }
  }
}
if (uiLocale !== locales.zh) translateShell();
languageSelect.value = preference;
languageSelect.options[0].textContent = { "zh-CN": "自动", "en-US": "Auto", "ja-JP": "自動" }[uiLocale]
  + " · " + languageSelect.querySelector(`option[value="${uiLocale}"]`).textContent;
languageSelect.addEventListener("change", () => {
  try {
    if (languageSelect.value) localStorage.setItem(languageKey, languageSelect.value);
    else localStorage.removeItem(languageKey);
    location.reload();
  } catch {
    languageSelect.value = preference;
    showToast(tr("无法保存语言偏好，请允许本站使用本地存储。"));
  }
});
