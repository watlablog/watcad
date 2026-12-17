# watcad
An AI-native, cross-platform 3D CAD system powered by NVIDIA SMLib, featuring parametric and direct modeling, Python automation, and conversational design with LLM.

現在はmacOS Apple Silicon上で、SMLibのビルド・検証（M0/M1）、3D表示と選択（M2）、英語のCAD画面・基本フィーチャー（M3）、Sketcherの作図・寸法／幾何拘束・トリム（M4）、リアルタイムの作図支援と3D上のスケッチ選択（M5）を実装しています。

## CADワークベンチを開く

下記の「画像と計測レポートを作る」と同じ公式SMLibソースとビルド環境が必要です。GUIは追加オプションで導入します。

```sh
uv sync --locked --extra gui
uv run --locked --extra gui python -m watcad.cli view
```

GUIは英語です。起動時は編集可能な4穴プレートだけを表示します。左上に背景が透過した仕様ツリー、右側にPart Designのツール、下部に次の操作の案内と選択情報があります。右上のXYZ軸はビューの回転に追従します。

```text
Part1
├─ XY plane
├─ YZ plane
├─ ZX plane
└─ PartBody
   ├─ Pad.1
   │  └─ Sketch.1
   └─ Pocket.1
      └─ Sketch.2
```

この段階の部品データはメモリ内だけで保持します。履歴付きファイルの保存・読込は次回の対象です。変更がある状態でNew Partや終了を選ぶと、破棄確認を表示します。

### スケッチからソリッドを作る

1. `File > New Part`で空の部品を開きます。
2. ツリーで`XY plane`を選び、右側の`Sketch`を押します。`Sketch`を先に押してから、基準平面やソリッドの平面状の面を選ぶ操作も使えます。
3. 右の `Rectangle` を押し、左ボタンで始点を指定します。押した時点で始点と矩形のマークが現れ、マウスに合わせて四辺と幅・高さが変わります。対角点をクリックするか、最初の押下から対角点までドラッグして離します。
4. 正確な寸法で描くには、対角点の確定前に数字を打つか `N` を押します。`Width` と `Height` を入力すると、プレビューと同じ向きに矩形を作ります。Tabで項目移動、Enterで確定、Escで入力を取り消します。
5. `Exit Sketcher` を押すと、未使用のスケッチが3D上で選択されます。そのまま `Pad` を押して長さを設定し、`Preview`、`OK` の順で押し出します。`Pad` を先に選んだ場合も、3Dの輪郭またはツリーからスケッチを指定できます。

`Pocket`は指定深さまたは`Through All`で材料を除去します。`Shaft`と`Groove`は、H/V軸または同じスケッチに作成した`Construction axis`を中心に、指定角度だけ回転して材料を追加・除去します。回転プロファイルは軸に接しても構いませんが、軸を横断できません。

### 作図とスナップ

- ツールは1クリックで1回、ダブルクリックで連続実行します。実行中はオレンジに変わります。Escで作図を終了し、確定済みの線は残ります。
- `Line` の矢印から `Profile`、`Point`、`Construction Axis` を、`Circle` の矢印から `Arc` を選びます。各グループのボタンには最後に使ったツールが残ります。
- 円は中心と半径の点、円弧は中心、始点、終点の順で反時計回りに描きます。`Profile` は始点クリックで閉じ、Enterで開いたまま終了します。座標や直径も数字または `N` から入力できます。
- 原点、端点、中心、中点、交点などに近づくと水色の目印と候補名が出ます。水平、垂直、平行、直交、接線の候補も表示し、成立する関係を拘束として追加します。作図中にShiftを押している間はスナップとグリッドへの吸着を解除します。

### 3Dでのスケッチ操作

- 未使用の輪郭と単独点は通常は白、マウスを重ねると水色、選択するとオレンジです。背景をクリックすると選択を解除し、輪郭は白で残ります。補助線と回転軸はSketcher内で表示します。
- フィーチャーで初めて使用したスケッチは、`OK` で作成に成功すると隠れます。プレビューやキャンセル、演算失敗では表示状態を維持します。
- ツリーでスケッチを選んでSpaceを押すか、右クリックから `Hide` / `Show` を選ぶと、個別に表示を切り替えられます。非表示の項目は薄い色です。
- 3Dでの輪郭選択には `Face` モードを使います。`Edge` はソリッドのエッジ選択用です。手前の面で隠れたスケッチはツリーから選択できます。輪郭やツリー項目をダブルクリックすると再編集できます。
- `Edit > Properties` で体積・重心・外形を確認できます。

### 寸法・拘束・トリム

- `Select / Edit`で点・端点・中心・曲線を選択します。Shift＋クリックで複数選択し、拘束ボタンの矢印から一致、水平／垂直、平行、直交、同心、接線、等長／等半径、対称、固定／解除を指定します。ツールを先に選び、対象を順に選択することもできます。対称は2要素→最後に対称軸を選択します。
- `Dimension`では長さ、距離、水平／垂直距離、角度、半径／直径を指定できます。対象の選択後、仮寸法をマウスで移動し、クリックすると実測値で配置します。2点の間は斜距離、範囲の上下は水平距離、左右は垂直距離が候補です。原点も選択できます。配置中に数字または`N`を入力すると値を指定できます。配置後はダブルクリックで値を変更し、ドラッグでラベルを移動します。
- 未拘束の図形は白、完全拘束は緑、補助図形は水色、選択はオレンジです。下部に残自由度（DOF）を表示します。拘束記号の選択で関連要素を強調し、Deleteで拘束を削除します。矛盾する寸法や拘束は確定せず、正常な状態を維持します。
- `Quick Trim`は線・円・円弧を対象にします。削除区間は赤、交点は水色で、削除対象の拘束は斜線と下部のID・件数で確認できます。クリックで確定し、Undoで図形と拘束をまとめて戻せます。円は部分削除すると円弧になります。円の部分削除に必要な2交点がない場合は全体を削除します。
- 歯車の`Sketch Settings`で`Grid`、`Auto Constraints`、`Show Constraints`、`Show Dimensions`を個別に切り替えます。初期グリッドは1 mmです。`Standard / Construction`は新しい図形の種類を切り替え、選択中の曲線にも適用します。補助図形はソリッドの輪郭から除外します。
- 開いたスケッチも保持できます。Padなどに使う際は、閉じた輪郭が必要です。隙間、分岐、交差、重複は確定を拒否します。スケッチから退出するときに後続フィーチャーの再計算に失敗した場合は、Sketcherに残って修正できます。

2D拘束計算とSMLibの3D形状生成は別々のワーカープロセスで実行します。外部3Dエッジの投影、スプライン、数式による寸法定義、履歴付き保存・読込は今回の対象外です。検証内容は[M4の記録](docs/m4-verification.md)と[M5の操作・性能検証](docs/m5-verification.md)を参照してください。

### 再編集とUndo/Redo

ツリーのSketch、Pad、Pocket、Shaft、Grooveをダブルクリックして再編集します。4穴サンプルのPad長さを変更すると、上面スケッチと貫通Pocketが追従します。対応する面が失われたり一意に特定できない場合は確定を拒否します。

`Edit > Undo/Redo`は確定した作図・編集を戻します。Sketcher内ではスケッチの変更だけを戻します。Previewは履歴を変更せず、Cancelで元の形状へ戻ります。形状演算に失敗しても最後の正常な文書を保持します。

### ビュー操作

| 入力 | 動作 |
|---|---|
| 左クリック／背景クリック | 選択／選択解除 |
| 左ドラッグ | 回転 |
| 中クリック／中ドラッグ | 指定した回転中心を画面中央へ移動／パン |
| 中を保持＋左または右を押してドラッグ | 回転 |
| 中を保持→右または左を1回クリックして離す→上下ドラッグ | ズーム |
| Ctrl＋中ドラッグ／ホイール | ズーム（Macでは物理Controlキー） |
| トラックパッドの2本指スクロール／ピンチ | パン／ズーム |
| Esc／F3 | 操作取消／ツリー表示切替 |

Sketcher内ではビューを平面に正対させ、左操作を作図・ハンドル編集に使います。パンとズームは使用できます。`Fit All`で全体表示、`Isometric`／`Top`／`Front`／`Right`で標準視点へ戻せます。

実際のMacのデスクトップ上でGUIを含むテストを実行する場合：

```sh
uv run --locked --extra gui pytest -q
```

SMLibは専用プロセス内で直列評価します。演算中もビューは操作可能で、Cancelした要求の結果は反映しません。詳細と検証記録は [M3の記録](docs/m3-verification.md) を参照してください。

## 画像と計測レポートを作る

前提：macOS arm64、XcodeのClang、Git、CMake 3.25以上、uv、Python 3.12。検証済み環境はmacOS 14.5、Clang 16、CMake 3.30.5、Python 3.12.4です。

リポジトリ直下に公式SMLibソースを用意します。既存コピーがある場合は未コミット変更を確認し、上書きしないでください。

```sh
git clone https://github.com/NVIDIA-Omniverse/usd-brep.git
git -C usd-brep checkout --detach 9701dd0cf4b8f4fe379290b3032e9407deb220df
```

次にプロジェクト専用の仮想環境を構築します。初回は依存取得の通信と、ネイティブ拡張のコンパイルが必要です。premake・Packman・OpenUSDは使用しません。

```sh
uv sync --locked
uv run --locked watcad verify --output .local/m1
```

最後に表示される `report.html` をブラウザで開いてください。macOSでは `open <表示されたreport.htmlのパス>` でも開けます。

- 穴なし・1穴・4穴の100×60×10 mmの板を、同じ視点と縮尺で比較します。
- 各形状の斜視図・上面図・Z=5 mm断面図、体積・重心・外形・合否を確認できます。
- HTMLには9枚の画像を埋め込んでおり、サーバーやネット接続なしで開けます。
- 同じ出力フォルダにPNG、`measurements.json`、ネイティブBRep（`.smb`）、メッシュ（`.npz`）も保存します。
- 1穴は(10,10)、4穴は四辺から10 mm、穴径は6 mm。1穴の重心は板中央から移動します。
- 実行ごとに新しい出力フォルダを作ります。必須検査に不合格があれば理由を記録し、終了コード1を返します。

`.smb` はSMLibの実形状の保存復元を調べる検証ファイルです。WATCADの履歴付き文書形式ではありません。`verify`は固定した3ケースの検証専用コマンドです。

## テストとビルド

```sh
uv run --locked pytest -q
```

M0のC++だけのビルド・テストも引き続き実行できます。Python拡張は追加しません。

```sh
cmake -S tools/smlib-native -B .local/m0-cmake/release \
    -G "Unix Makefiles" -DCMAKE_BUILD_TYPE=Release -DCMAKE_OSX_ARCHITECTURES=arm64
cmake --build .local/m0-cmake/release --parallel 4
ctest --test-dir .local/m0-cmake/release -V --output-on-failure
```

公式ソースは指定コミットの追跡ファイルが未変更であることを構成時に確認します。別配置の場合はCMakeの `WATCAD_USD_BREP_SOURCE_DIR` で指定できます。
Python拡張はscikit-build-coreとpybind11でビルドし、SMLib・SM_APIの共有ライブラリと一緒に仮想環境へ配置します。カーネル呼出しは直列で、Pythonへはコピーした座標と計測値だけを返します。

C++接続やCMake定義を変更した場合は、`uv sync --locked --reinstall-package watcad` で拡張を再ビルドしてください。

生成物・外部ソース・仮想環境・キャッシュはGit管理対象外です。依存バージョンは `uv.lock` と `pyproject.toml` で固定しています。

検証の詳細：[M0の記録](docs/m0-verification.md) / [M1の記録](docs/m1-verification.md) / [M2の記録](docs/m2-verification.md) / [M3の記録](docs/m3-verification.md)
