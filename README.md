# WATCAD

WATCAD は、機械部品の設計・組立・静解析ができる 3D CAD です。
Python で操作画面と履歴を管理し、NVIDIA USD BRep の SMLib でソリッドやサーフェスを生成します。
**Part Design** では、スケッチや ShapeSet の曲線から部品を作り、寸法や加工履歴を `.watPart` に保存します。
**Assembly Design** では、複数の部品を参照し、軸や面を合わせて配置します。
下の冷却ファンは 4 種類の部品で構成し、ねじ 4 本は同じ部品を参照しています。配置と組立拘束は `.watProduct` に保存します。

現在は Apple Silicon 搭載 Mac で動く開発版です。Python Console と WATCAD AI の Model モードから、
共通の作図関数で穴を計測し、別の Body に簡易ボルトを作るなどの操作ができます。
AI による部品の変更は 3D プレビューで確認し、Apply で確定します。
[材料を設定](docs/manual/materials.md)すると、部品の質量や慣性を比較できます。
**[Simulation](docs/manual/simulation-workbench.md)** では、同じ部品に材料や荷重の異なる解析ケースを作り、変位と応力を比較できます。条件と計算結果は部品を参照する `.watSim` に保存します。[WATCAD の全体構想](docs/architecture.md)

[![WATCADのAssembly Designで開いた冷却ファン。7枚の羽根を持つ羽根車とフレームを、4本のねじでL字ブラケットに取り付けた組立](docs/assets/screenshots/cooling-fan.jpg)](docs/manual/samples.md)

**[チュートリアル](docs/tutorials/README.md)** · [操作マニュアル](docs/README.md) · [サンプルを開く](docs/manual/samples.md) · [開発者向けガイド](docs/development/README.md)

初めての方は、白紙から [4穴プレートを作る](docs/manual/tutorial.md)、[ボルトを組み付ける](docs/tutorials/product-bolted-plate.md)、[片持ち梁を作ってたわみを測る](docs/tutorials/analysis-cantilever.md) のいずれかから始められます。

## 初回ビルド

macOS のターミナルで、次の環境を用意してください。

- Apple Silicon のネイティブ環境（`uname -m` が `arm64`）
- Xcode の Clang、Git、CMake 3.25 以上
- uv、Python 3.12（プロジェクト用の仮想環境は uv が作成）

### 1. WATCAD と形状カーネルを取得する

```sh
git clone https://github.com/watlablog/watcad.git
cd watcad
git clone https://github.com/NVIDIA-Omniverse/usd-brep.git usd-brep
git -C usd-brep checkout --detach 9701dd0cf4b8f4fe379290b3032e9407deb220df
```

`usd-brep` は WATCAD とは別のリポジトリです。すでに取得済みなら、
[コミットと変更の有無を確認](docs/development/build.md)してから進めてください。

### 2. ビルドして起動する

```sh
uv sync --locked --extra gui
uv run --locked --extra gui watcad view
```

初回の `sync` で依存パッケージを取得し、SMLib、SM_API、Python 拡張をコンパイルします。
WATCAD 側の CMake 設定を使うため、premake、Packman、OpenUSD の準備は不要です。
次回からは `watcad` フォルダで 2 行目だけを実行します。

### 以前のバージョンから更新する場合

Circular Pattern の不等ピッチと Body 全体の繰り返し、3D スプライン、サーフェス、計測ツール、ブーリアン演算、複数ソリッドの処理には新しいネイティブ拡張が必要です。以前のビルドを使っている場合は、
WATCAD を閉じ、ソースの更新後に次のコマンドで一度再ビルドしてください。

```sh
uv sync --locked --extra gui --reinstall-package watcad
```

[環境の確認・再ビルド・エラー対処](docs/development/build.md) · [動作テスト・計測レポート](docs/development/testing.md)

## サンプルを開く

**Help > Samples** から画像をクリックすると、未保存の独立したコピーが開きます。**Parts**（部品）、**Products**（組立）、**Analysis**（計算済みの解析）の順に並びます。
自分で作るときは、[全14作例の画像一覧](docs/tutorials/README.md#サンプルから選ぶ)から同じ名前のページを開いてください。

| [Cooling Fan Unit](src/watcad/assets/samples/fan) | [Bolted Plate](src/watcad/assets/samples/basics) |
|---|---|
| [![冷却ファンとL字ブラケット](src/watcad/assets/samples/fan/Cooling%20Fan%20Unit.png)](docs/manual/samples.md) | [![4穴プレートと4本のボルト](src/watcad/assets/samples/basics/Assembly.png)](docs/manual/assembly.md) |
| `Impeller.1` を選んで [Manipulation](docs/manual/samples.md#羽根車だけを回す) で回転。部品を開き [Circular Pattern](docs/manual/circular-pattern.md) で羽根を増減できます。 | 4 穴プレートとボルトの組立です。[Fix・Coincidence・Contact](docs/manual/assembly.md) を順に試せます。 |

組立の初回保存で、新しいフォルダに `.watProduct` と参照部品がまとまります。[サンプル一覧と保存方法](docs/manual/samples.md)

## 静解析を試す（任意）

**Help > Samples > Analysis > Cantilever Bending** で、片持ち梁の計算済みの変位分布が開きます。**Compare** から 100 N と 50 N の結果を比較できます。画面下の **Section View** で[内部の要素や応力分布](docs/manual/simulation-workbench.md#断面を見る)も確認できます。保存済みの結果を見るだけなら GUI の初回ビルドで試せます。

**Help > Samples > Analysis > Kirsch Plate Quarter** では、穴を開けた板の引張応力を調べられます。**Results** の [Probe と Path](docs/manual/probe-path.md) で、穴の周りのどこに応力が集中するかをグラフで確認できます。

荷重や形状を変えて再計算する場合は、WATCAD を閉じて解析用の依存パッケージを追加します。次回からは 2 行目で起動できます。

```sh
uv sync --locked --extra gui --extra sim --reinstall-package watcad
.venv/bin/watcad view
```

梁の作図から始める場合は [片持ち梁のチュートリアル](docs/tutorials/analysis-cantilever.md) へ。**Help > Samples > Parts > Cantilever Beam** を開いている場合は [解析条件の設定](docs/tutorials/analysis-cantilever.md#解析を始める) から進められます。[Simulation の操作マニュアル](docs/manual/simulation-workbench.md)

**Tools > Verification** から、編集中の文書を変更せずに片持ち梁と円孔板を計算できます。コマンドで試す場合は次のいずれかを実行してください。

```sh
.venv/bin/watcad verify all --quick
.venv/bin/watcad verify all --full
```

Quick は小規模な動作確認です。Full は TET4 と TET10 を比較し、既定の最細 TET10 で精度を判定します。計算後に表示される `report.html` をブラウザで開いてください。[実測結果・適用範囲・未達項目](docs/manual/verification.md) · [Python API](docs/manual/verification-api.md)

梁の先端に 100 N を加えたときのたわみと、4 穴プレートの荷重配分を自動検証するには次を実行します。

```sh
.venv/bin/watcad sim verify --output .local/verification
.venv/bin/watcad sim view .local/verification/fine
```

初回の検証レポートは `.local/verification/report.html` です。再実行時は表示された新しい出力先を使ってください。
[メッシュ設定と品質評価](docs/manual/sim-mesh.md) · [理論値との比較・コマンド操作・Python API](docs/manual/simulation.md)

## 最初の操作

起動時は白い作業領域の中央に、立方体と「WATCAD」の文字が淡いグレーで表示されます。`File` メニューから部品や組立を作成するか、保存したファイルを画面にドロップすると、文書に合ったツールが表示されます。

| 試したいこと | 操作 |
|---|---|
| サンプルを回してみる | `Help > Samples > Four-Hole Plate` を選び、3D 画面を左ドラッグ。ホイールで拡大・縮小 |
| 穴の間隔を測る | 下部の [Measure Between](docs/manual/measure.md) で短辺側の2穴の縁を選択。中心間は40 mm、両方を `Edge only` にすると隙間は34 mm |
| 材料を変えて質量を比べる | 4 穴プレートに [Apply Material](docs/manual/materials.md) で SS400 を指定し、`Measure Inertia` で質量を確認。A5052 に替えると約 462 g から約 158 g になります |
| 板の厚さを変える | ツリーの `Pad.1` をダブルクリックし、`Length` を `12` mm に変更。`Preview` で確認して `OK` |
| 部品を一から作る | `File > New Part` で `XY plane` を選んで `Sketch` を開始。[図解付きの作例](docs/manual/tutorial.md)へ |
| 断面を取り出す | [Intersection](docs/manual/shape-operations.md) で 4 穴プレートの `PartBody` と高さ 5 mm の平面を指定し、`Preview` で外周と穴 4 つを確認 |
| 補助平面を作る | 右端の [Plane](docs/manual/geometry.md) で `Offset from plane` を選択し、`XY plane` から 5 mm 離れた平面を作成。作った平面を選び `Sketch` を開始 |
| 羽根の間隔を個別に変える | `Help > Samples > Impeller` の `CircularPattern.1` を開き、[Variable pitch](docs/manual/circular-pattern.md#羽根の間隔を個別に変える) をオンにして画面の角度値をダブルクリック |
| 加工を別の Body に適用する | ツリーで [加工をコピー](docs/manual/body-copy.md#加工を別の部品で使う) して貼り付け先を選び、⌘V。パターンを Body に貼るとその立体全体を、Pocket に貼るとその切削を繰り返せます |
| 加工履歴ごと別の部品にコピーする | サンプルのツリーで `PartBody` を選んで ⌘C。`File > New Part` で新しい部品を開き、⌘V |
| 部品を組み立てる | ツリー最上段の**部品名**を選んで ⌘C。`File > New Product` で ⌘V。[Fix で固定し、別部品を組み付ける](docs/manual/assembly.md) |
| 完成した立体だけをコピーする | コピー後、貼り付け先のツリーで部品名を右クリックし、[`Paste... > As Result`](docs/manual/body-copy.md) を選択 |
| 2つの立体を組み合わせる | ツリーで工具の `Body.2` を右クリックし、[Boolean Operations](docs/manual/boolean.md) から `Add` や `Remove` を選択 |
| 円柱の片側だけを取り除く | [作例](docs/m27/Union%20Trim.watPart) を開き、`UnionTrim.1` をダブルクリック。[削除部分の半透明表示](docs/manual/boolean.md)を確認 |
| 参照先を含めて保存する | [`File > Save Management…`](docs/manual/files.md) で部品・組立・解析の保存先と参照関係を確認。変更済みの文書をまとめて保存するには `Save All` |
| 履歴ごと保存する | [`File > Save As…`](docs/manual/files.md) で `.watPart` を作成。再編集は `File > Open…` から |
| コードで部品を作成する | [`Tools > Python Console`](docs/manual/python.md) で `Four-hole plate` または `Plate with simple bolt` を選び、`Run`。ログインは不要です |
| AI に質問・作図を依頼する | [`View > WATCAD AI`](docs/manual/ai.md) を開きます。初期設定の `Model` は開いている全タブの部品名と要約を送るため、送信前に `Review` で確認してください。文章だけで質問するときは `Chat`。個人の ChatGPT Pro を想定した試験機能です。初回送信前にクレジット利用と週間上限を確認してください |

標準サンプルを開いた状態で起動するには、次のコマンドを使います。

```sh
uv run --locked --extra gui watcad view --holes 4
```

4 穴プレートに丸みを加えた例は [Plate R1.watPart](docs/m24/Plate%20R1.watPart) です。
`File > Open…` から開けます。黄色い `Warning` は指定半径を保って再計算できたことを示します。
変更を残すときは `Save As…` で自分用の部品を作成してください。

## ドキュメント

- [マウスとトラックパッド](docs/manual/navigation.md) · [アイコン一覧](docs/manual/icons.md) · [ショートカット](docs/manual/shortcuts.md)
- [スケッチの作図](docs/manual/sketcher.md) · [押し出しと切削](docs/manual/pad-pocket.md) · [フィレットと面取り](docs/manual/fillet-chamfer.md) · [円形パターン](docs/manual/circular-pattern.md)
- [基準要素、3D 曲線、サーフェス](docs/manual/geometry.md) · [ShapeSet の整理](docs/manual/shapeset-management.md)
- [断面の作成、円筒への投影、サーフェスの分割とトリム](docs/manual/shape-operations.md)
- [Body の作成](docs/manual/bodies.md) · [ブーリアン演算と領域の選択](docs/manual/boolean.md)
- [距離・角度・半径・質量の計測と結果の保存](docs/manual/measure.md)
- [複数部品の表示](docs/manual/windows.md) · [Body のコピーと参照の修復](docs/manual/body-copy.md) · [保存とファイルの互換性](docs/manual/files.md)
- [Assembly Design の部品配置・組立拘束・参照の更新](docs/manual/assembly.md)
- [WATCAD AI の使い方と利用設定](docs/manual/ai.md) · [AI 連携の設計と検証手順](AI_INTEGRATION.md)
- [Python Console とコード履歴](docs/manual/python.md) · [作図関数リファレンス](docs/development/python-api/README.md)
- [操作で困ったとき](docs/manual/troubleshooting.md) · [開発・検証記録](docs/development/verification.md)
- [WATCAD ロゴの設計とアプリアイコン](docs/brand/README.md)

## ライセンス

WATCAD 本体は [MIT License](LICENSE) で提供します。
[USD BRep](https://github.com/NVIDIA-Omniverse/usd-brep) などの外部依存にはそれぞれのライセンスが適用されます。
