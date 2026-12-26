[WATCAD に戻る](../../README.md) · [初期案から E4+ までの比較](studies.md)

# WATCAD のロゴ

<img src="watcad.png" width="560" alt="WATCADの横長ロゴ">

上面の **A** を共有することで、ひとつの立方体に **WAT** と **CAD** を収めました。左面の C が W を、右面の D が T を囲んでいます。上面の白抜きの A の内側は、C と D と同じダークネイビーです。

## 素材

| 用途 | 形式 |
|---|---|
| シンボル | [SVG](../../src/watcad/assets/app-icon.svg) · [PNG 1024 px](icons/watcad-1024.png) |
| 文字ロゴ | [SVG](../../src/watcad/assets/wordmark.svg) |
| シンボルと文字ロゴ | [横長 SVG](watcad.svg) · [ダークモード用 SVG](watcad-dark.svg) · [白背景 PNG](watcad.png) |
| 白紙画面のロゴ | [白とグレーの横長 SVG](../../src/watcad/assets/workspace.svg) |
| アプリの配布用 | [macOS ICNS](icons/watcad.icns) · [Windows ICO](icons/watcad.ico) · [各サイズのPNG](icons/) |

<img src="icons/watcad-128.png" width="128" alt="128 px">　<img src="icons/watcad-64.png" width="64" alt="64 px">　<img src="icons/watcad-32.png" width="32" alt="32 px">　<img src="icons/watcad-16.png" width="16" alt="16 px">

起動中の Dock にはカラーのシンボルを使います。文書が開いていないときは、白とグレーの立方体を文字の左に添え、全体を作業領域の中央に表示します。横幅は作業領域の 60％（上限 960 論理ピクセル）です。背面の文字を文字高の 7％ 右、5.25％ 下にずらし、重ねてからロゴ全体の不透明度を 18％ にします。

[起動時の画面を見る](../assets/tutorials/13-blank.jpg)

## 立方体の作り方

[作図プログラム](../../tools/brand_geometry.py) の `Design` に寸法を集約しています。単位は立方体の一辺を 100 としたときの長さです。角度だけは度数法で指定します。

| パラメータ | 採用値 | 意味 |
|---|---:|---|
| `cube_size` / `projection_angle` | 100 / 30° | 各面に正方形を用い、左右の傾斜を 30° と 150° にする |
| `face_gap` | 9 | 3 本の面境界で、線に直角に測った白いすき間 |
| `frame_width` / `inner_margin` | 14.4 / 7.4 | C と D の枠の太さと、内側の文字までの基準余白 |
| `letter_width` / `t_stem_width` | 12.6 / 13.5 | 文字の基準幅と T の縦棒。枠の 87.5％ と約 94％ |
| `w_width` | 60 | 左面での W の幅。中央の交差部分は細く補正 |
| `chamfer_size` | 18 | D の右上と右下で、投影前に等しく切り取る長さ |
| `a_triangle_size` / `a_bar_width` / `a_rim_width` | 44 / 10 / 12 | A の内側の三角の底辺、横棒の厚み、上面の縁の太さ |
| `primary_color` / `secondary_color` | `#16BFB5` / `#243443` | ターコイズとダークネイビー。すき間は白、外は透明 |

D の外側は面の座標で上下を等しく面取りします。投影後も枠の厚みを一定にするため、内側の輪郭は斜線ごとに法線方向へオフセットします。投影によって上下の面取りの見かけの長さは変わります。

次の図では左から、D の面取りを 20、18、16 に変えました。T は縦棒の幅、A は三角の底辺の長さです。中央の案を採用しています。

![3組の寸法と明暗の異なる背景での見え方](proportions.png)

## 再生成と検証

[ビルド環境](../../README.md#初回ビルド)を用意して、リポジトリのルートから実行します。

```sh
uv run --locked --extra gui python tools/brand_geometry.py
uv run --locked --extra gui python tools/export_app_icons.py
uv run --locked --extra gui python -m pytest -q tests/test_brand_geometry.py
```

最初のコマンドで SVG 4 点を更新し、次のコマンドでカラーのシンボルから PNG・ICNS・ICO を出力します。アプリが使う SVG は Python パッケージに含まれます。通常の起動時にこの手順を実行する必要はありません。
