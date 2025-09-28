# X 自動投稿システム

ローカル環境で常駐させ、ランダムな間隔でX(旧Twitter)に投稿するPythonスクリプトです。仕様書の要件(1〜3時間のランダムなインターバル、`.env`での秘密情報管理)を満たしつつ、投稿本文はJSONファイルから読み込みます。

## セットアップ手順
1. Python 3.10 以降を用意します。
2. 仮想環境を作成して有効化します。
   ```bash
   python3 -m venv .venv
   source .venv/bin/activate  # Windows は .venv\Scripts\activate
   ```
3. 依存パッケージをインストールします。
   ```bash
   pip install -r requirements.txt
   ```
4. `.env.example` をコピーし、X API キーを設定します。
   ```bash
   cp .env.example .env
   # .env を開いて TWITTER_* の値を入力
   ```
5. 投稿したい本文を `data/posts.json` に用意します。

## 投稿データの形式
`data/posts.json` は配列をルートに持つJSONです。各要素は文字列または `post` キーを含むオブジェクトで、いずれも投稿本文を表します。例:

```json
[
  {
    "post": "Bitcoinでの資産運用って、筋トレと似てるんだよね\n毎日の積み重ねが大事で、いきなり大きな成果は出ない\nランニング感覚でコツコツ続けるのが一番強い\n\n#Bitcoin #投資 #資産運用\nhttps://www.coindeskjapan.com/"
  },
  {
    "post": "最近Ethereumが熱いけど、アニメやゲーム業界との相性も抜群\nNFTやメタバースの未来、ちょっとワクワクするよね\n\n#Ethereum #crypto\nhttps://coinpost.jp/"
  }
]
```

- 280文字を超える投稿は警告対象です (自動分割はしません)。
- 空文字や `post` キーがない要素はスキップされます。

## 使い方
### 通常運転
```bash
python main.py
```
- 投稿内容をランダムにシャッフルし、1〜3時間のランダム間隔で投稿します。
- 投稿一覧はループごとにJSONを読み直すため、ファイルを書き換えれば次ループから反映されます。

### オプション
- `--dry-run`: 実際に投稿せず、送信予定の本文をログに出力して終了します。
- `--once`: 1件だけ投稿して終了します。
- `--min-delay` / `--max-delay`: インターバルを分単位で上書きできます (例: `--min-delay 120 --max-delay 240`).
- `--posts-file`: デフォルト(`data/posts.json`)以外のJSONファイルを指定します。

## 運用のヒント
- 投稿ファイルは UTF-8 で保存してください。
- 長時間稼働させる場合は、プロセス監視ツール(systemd, launchd, pm2 など)で常駐化するのがおすすめです。
## 投稿の並び替え・統合
`python shuffle_posts.py` を実行すると、`data` 配下のJSONファイルをすべて読み込み、投稿をランダムに並び替えたうえで単一のJSONファイルに統合します。処理済みのファイルは `data/archive/<timestamp>/` に退避します。

```bash
python shuffle_posts.py --seed 123  # seedは任意
```

- `--dry-run` で実際の書き込みや退避なしに内容を確認できます
- `--output` で出力先ファイルを変更できます (既定: `data/posts.json`)
- `--archive-dir` で退避先を変更できます (既定: `data/archive`)
- `--seed` を指定すると再現性のある順番になります



