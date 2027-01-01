# バスケまとめ｜案B　試合会場の得点板

2027-01-02 から全ページがこの見た目。見た目は `site.css`、動きは `site.js`。

## 共通の決まり

- 背景は #101215、ヘッダーは #090B0E、得点板の周囲と表は #1C2025、強調する面は #292F36。本文 #F8FAFC、補足 #BDC6CE。ライム #CCF43B は現在地・導線・見出しの斜線・重要な数字に絞る。ライムの面には黒文字。
- 本文は端末のゴシック体で16px、行高1.7、長文1.9。補足13〜14px。見出しは大22〜40px、中20〜26pxを基本に、日付やリーグ名は一段小さく。得点は同梱のBarlow Condensed 800、スマホの主試合76px、ほか42px。表は等幅数字で桁を揃える。
- 余白は4・8・12・16・24・32・48・64px。左右16px、全体幅1160px以内、記事本文760px以内。760pxから記事と順位を並べ、1024pxからナビを常時表示。
- 押せる範囲は高さ44px以上。キーボードの現在位置をライムの輪郭で示す。文字のコントラストは4.5対1以上。本文のリンクには下線を付ける。

## 自動生成での扱い

- サイト本体は `scripts/page_assets.py` の `prepare` で共通の見た目を適用する。共通CSSとJSは同じ版番号を付ける。カレンダーには専用CSS・JSを加える。ヘッダーとブラウザのテーマ色は #090B0E。
- トップと結果一覧は、直近の確定日のうち開始時刻が遅い3試合までを大きく表示する。4試合目以降は一覧の小さい行で読める。延長は点数と重ならないよう下段に出す。試合前・未確定・延期・中止の点数は「—」。日付を月日と曜日で明記する。
- 記事HTMLは保存時の形を保つ。本文全体は760px以内。画像があるデイリーと分析記事は1024pxから見出しと画像を並べる。スタッツの表と順位表のある固定ページは1000px以内。横長の表だけがスクロールする。広告の仮枠は非表示。
- スタッツの保存済みの所属名は、ブラウザ表示時に短縮名と同じ色の線を添える。JSなしでも得点・順位・チーム名を表示する。

## 実装の分担

- `home_sections.py` で得点板 → 次の対戦 → 大きな記事1本と小さな記事3本 → 東西各5位まで → 外部更新の順に出す。予定は冒頭3試合と全件へのリンク。外部は4種類各2件と既存一覧へのリンク。スマホは公式発信だけ初めから開く。
- `browse_ui.py` で直近の確定試合を開始時刻の遅い順に並べ、トップと結果一覧で同じ `.scoreboard` を使う。左ホーム・右アウェー。勝者には「勝利」。過去分は `.match-row`。未確定の状態表示は元の判定を保つ。
- `club_color.py` の完全一致で `data-club` を付ける。`team_colors.json` の値を `--club` に、白黒のうちコントラストが高い方を `--ink` に設定。無指定は中立色。得点板は左右の面、順位と選手欄は名前の横の線で所属を示す。
- `build.py` で共通ヘッダーと既存フッターを出す。CSSは `site.css` のみ。記事本文・メタ情報・計測タグ・広告・出典と更新日時は生成元を維持。記事画像は既存の16:9を切らずに使う。
- 表は行・列見出しを付け、地区別に分ける。幅が足りないときは `.tablewrap` の中だけ横移動。選手名や部門名を固定する。`site.js` はメニュー、日付切替、表の移動案内、PCの外部欄の初期展開を担当。JSなしではナビと全日付を表示する。

## デジタル庁デザインシステム

閲覧できたページは[トップ](https://design.digital.go.jp/dads/)、[タイポグラフィ](https://design.digital.go.jp/dads/foundations/typography/)、[リンクテキスト](https://design.digital.go.jp/dads/foundations/link-text/)、見出しの[概要](https://design.digital.go.jp/dads/components/heading/)・[使い方](https://design.digital.go.jp/dads/components/heading/usage/)、テーブルの[概要](https://design.digital.go.jp/dads/components/table/)・[使い方](https://design.digital.go.jp/dads/components/table/usage/)・[アクセシビリティ](https://design.digital.go.jp/dads/components/table/accessibility/)。

[components/link-text/](https://design.digital.go.jp/dads/components/link-text/) は開けなかった。上記の基本デザイン内の「リンクテキスト」を参照した。
