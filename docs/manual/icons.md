[← ショートカット](shortcuts.md) · [操作マニュアル](../README.md) · [4穴プレートを作る →](tutorial.md)

# アイコンから操作を探す

**アイコンか英語名をクリック**すると詳しい手順を開きます。右側は左下の三角、下部は左上の三角で一覧が開きます。
表には固定の並びを掲載しています。その手前に直近の選択がもう1つ表示されます。[展開例を見る](interface.md#アイコンの本体と三角を使い分ける)

## 立体を作る · Part Design

| アイコン | 画面上の名前 | 操作 |
|:---:|---|---|
| [<img src="../assets/icons/sketch.png" alt="Sketch" width="32">](sketcher.md) | [Sketch](sketcher.md) | 平面を選び Sketcher を始める |
| [<img src="../assets/icons/pad.png" alt="Pad" width="32">](pad-pocket.md) | [Pad](pad-pocket.md) | 輪郭を押し出して材料を追加する |
| [<img src="../assets/icons/pocket.png" alt="Pocket" width="32">](pad-pocket.md#止まり穴と貫通穴を比べる) | [Pocket](pad-pocket.md#止まり穴と貫通穴を比べる) | 輪郭を押し出して材料を削る |
| [<img src="../assets/icons/shaft.png" alt="Shaft" width="32">](shaft-groove.md) | [Shaft](shaft-groove.md) | 断面を軸の周りに回して立体を作る |
| [<img src="../assets/icons/groove.png" alt="Groove" width="32">](shaft-groove.md) | [Groove](shaft-groove.md) | 断面を回して溝を削る |
| [<img src="../assets/icons/edgefillet.png" alt="Edge Fillet" width="32">](fillet-chamfer.md) | [Edge Fillet](fillet-chamfer.md) | 選んだエッジを同じ半径で丸める |
| [<img src="../assets/icons/chamfer.png" alt="Chamfer" width="32">](fillet-chamfer.md#chamfer-で2方向の長さを指定する) | [Chamfer](fillet-chamfer.md#chamfer-で2方向の長さを指定する) | 長さと角度、または2方向の長さで面取りする |
| [<img src="../assets/icons/circularpattern.png" alt="Circular Pattern" width="32">](circular-pattern.md) | [Circular Pattern](circular-pattern.md) | Pad・Pocket・Body 全体を等ピッチまたは不等ピッチで円形に配置する |
| [<img src="../assets/icons/body.png" alt="Body" width="32">](bodies.md) | [Body](bodies.md) | Insert メニューから空の Body を追加する |

## 部品を組み立てる · Assembly Design

| アイコン | 画面上の名前 | 操作 |
|:---:|---|---|
| [<img src="../assets/icons/assembly-product.png" alt="Assembly Design" width="32">](assembly.md) | [Assembly Design](assembly.md) | 組立の画面を開く |
| [<img src="../assets/icons/assembly-fix.png" alt="Fix" width="32">](assembly.md#プレートを固定する) | [Fix](assembly.md#プレートを固定する) | 部品や子 Product の位置と姿勢を固定する |
| [<img src="../assets/icons/assembly-fix-together.png" alt="Fix Together" width="32">](assembly.md#拘束を選ぶ) | [Fix Together](assembly.md#拘束を選ぶ) | 複数の部品をまとめ、相対位置を固定する |
| [<img src="../assets/icons/assembly-coincidence.png" alt="Coincidence" width="32">](assembly.md#ボルトの軸と座面を合わせる) | [Coincidence](assembly.md#ボルトの軸と座面を合わせる) | 2 軸や平面、点を一致させる |
| [<img src="../assets/icons/assembly-contact.png" alt="Contact" width="32">](assembly.md#ボルトの軸と座面を合わせる) | [Contact](assembly.md#ボルトの軸と座面を合わせる) | 2 面を接触させる |
| [<img src="../assets/icons/assembly-offset.png" alt="Offset" width="32">](assembly.md#拘束を選ぶ) | [Offset](assembly.md#拘束を選ぶ) | 面や軸の間隔を指定する |
| [<img src="../assets/icons/assembly-angle.png" alt="Angle" width="32">](assembly.md#拘束を選ぶ) | [Angle](assembly.md#拘束を選ぶ) | 角度、平行、垂直を指定する |
| [<img src="../assets/icons/assembly-manipulation.png" alt="Manipulation" width="32">](assembly.md#ボルトの軸と座面を合わせる) | [Manipulation](assembly.md#ボルトの軸と座面を合わせる) | 部品をドラッグや数値入力で移動・回転する |
| [<img src="../assets/icons/assembly-update.png" alt="Update" width="32">](assembly.md#保存と更新) | [Update](assembly.md#保存と更新) | 参照と拘束を更新し、配置を計算する |

## Body を組み合わせる · Boolean Operations

| アイコン | 画面上の名前 | 操作 |
|:---:|---|---|
| [<img src="../assets/icons/add.png" alt="Add" width="32">](boolean.md) | [Add](boolean.md) | 2つ以上のBodyの材料を合わせる |
| [<img src="../assets/icons/remove.png" alt="Remove" width="32">](boolean.md) | [Remove](boolean.md) | 工具の形に削る |
| [<img src="../assets/icons/assemble.png" alt="Assemble" width="32">](boolean.md) | [Assemble](boolean.md) | 工具の正負に従って足す・引く |
| [<img src="../assets/icons/intersect.png" alt="Intersect" width="32">](boolean.md) | [Intersect](boolean.md) | 重なる部分だけを残す |
| [<img src="../assets/icons/uniontrim.png" alt="Union Trim" width="32">](boolean.md) | [Union Trim](boolean.md) | 交差で区切られた部分を選んで残す・取り除く |
| [<img src="../assets/icons/removelump.png" alt="Remove Lump" width="32">](boolean.md) | [Remove Lump](boolean.md) | 離れた立体を消す、閉じた空洞を埋める |

## 基準要素・3D 曲線・サーフェス · Part Design

| アイコン | 画面上の名前 | 操作 |
|:---:|---|---|
| [<img src="../assets/icons/shapeset.png" alt="ShapeSet" width="32">](geometry.md) | [ShapeSet](geometry.md) | 基準要素や曲面をまとめて管理する |
| [<img src="../assets/icons/plane.png" alt="Plane" width="32">](geometry.md) | [Plane](geometry.md) | オフセット平面、傾斜平面、3点平面、接平面などを作る |
| [<img src="../assets/icons/point.png" alt="Point" width="32">](geometry.md) | [Point](geometry.md) | 空間に点を置く、穴の中心や曲線上の点を求める |
| [<img src="../assets/icons/line.png" alt="Line" width="32">](geometry.md) | [Line](geometry.md) | 2点を結ぶ、指定方向や面の法線に沿った直線を作る |
| [<img src="../assets/icons/circle.png" alt="Circle" width="32">](geometry.md) | [Circle](geometry.md) | 平面や軸を指定して空間に円を作る |
| [<img src="../assets/icons/arc.png" alt="Arc" width="32">](geometry.md) | [Arc](geometry.md) | 角度や通過点を指定して円弧を作る |
| [<img src="../assets/icons/spline.png" alt="Spline" width="32">](geometry.md) | [Spline](geometry.md) | 複数の点を通る滑らかな 3D 曲線を作る |
| [<img src="../assets/icons/extrude.png" alt="Extrude" width="32">](geometry.md) | [Extrude](geometry.md) | 輪郭を押し出して側面を作る |
| [<img src="../assets/icons/revolve.png" alt="Revolve" width="32">](geometry.md) | [Revolve](geometry.md) | 曲線を軸のまわりに回転して面を作る |
| [<img src="../assets/icons/fill.png" alt="Fill" width="32">](geometry.md) | [Fill](geometry.md) | 同じ平面にある閉じた輪郭から面を作る |
| [<img src="../assets/icons/projection.png" alt="Projection" width="32">](shape-operations.md) | [Projection](shape-operations.md) | 点や曲線を平面や曲面に投影する |
| [<img src="../assets/icons/intersection.png" alt="Intersection" width="32">](shape-operations.md) | [Intersection](shape-operations.md) | 立体の断面、面の交線、曲線の交点を作る |
| [<img src="../assets/icons/boundary.png" alt="Boundary" width="32">](shape-operations.md) | [Boundary](shape-operations.md) | 外周や穴の輪郭、曲線の端点を取り出す |
| [<img src="../assets/icons/extract.png" alt="Extract" width="32">](shape-operations.md) | [Extract](shape-operations.md) | 面、辺、点を取り出す。接線が連続する隣の面も指定可能 |
| [<img src="../assets/icons/join.png" alt="Join" width="32">](shape-operations.md) | [Join](shape-operations.md) | 複数の曲線や面をつなぐ |
| [<img src="../assets/icons/split.png" alt="Split" width="32">](shape-operations.md) | [Split](shape-operations.md) | 曲線やサーフェスを分割し、残す部分を選ぶ |
| [<img src="../assets/icons/trim3d.png" alt="Trim" width="32">](shape-operations.md) | [Trim](shape-operations.md) | 交差する 2 本の曲線や 2 枚の面を互いに切り詰めてつなぐ |

## スケッチを描く · Sketcher

| アイコン | 画面上の名前 | 操作 |
|:---:|---|---|
| [<img src="../assets/icons/select.png" alt="Select / Edit" width="32">](sketcher.md) | [Select / Edit](sketcher.md) | 図形を選ぶ、ドラッグする、寸法を編集する |
| [<img src="../assets/icons/line.png" alt="Line" width="32">](sketcher.md#作図ツールの選び方) | [Line](sketcher.md#作図ツールの選び方) | 始点と終点で線分を作る |
| [<img src="../assets/icons/profile.png" alt="Profile" width="32">](sketcher.md#折れ線を閉じる) | [Profile](sketcher.md#折れ線を閉じる) | 折れ線を描く。始点で閉じるか Enter で終える |
| [<img src="../assets/icons/rectangle.png" alt="Rectangle" width="32">](tutorial.md#板を作る) | [Rectangle](tutorial.md#板を作る) | 対角の2点または幅と高さで矩形を作る |
| [<img src="../assets/icons/circle.png" alt="Circle" width="32">](tutorial.md#穴を開ける) | [Circle](tutorial.md#穴を開ける) | 中心と円周、または数値の直径で円を作る |
| [<img src="../assets/icons/arc.png" alt="Arc" width="32">](sketcher.md#作図ツールの選び方) | [Arc](sketcher.md#作図ツールの選び方) | 中心、始点、終点の順で円弧を描く |
| [<img src="../assets/icons/point.png" alt="Point" width="32">](sketcher.md#作図ツールの選び方) | [Point](sketcher.md#作図ツールの選び方) | 寸法や拘束の基準点を置く |
| [<img src="../assets/icons/axis.png" alt="Construction Axis" width="32">](shaft-groove.md#どの軸を使うか) | [Construction Axis](shaft-groove.md#どの軸を使うか) | 回転軸などに使う直線を描く |
| [<img src="../assets/icons/dimension.png" alt="Dimension" width="32">](dimensions.md) | [Dimension](dimensions.md) | 長さ、距離、角度、直径、半径を指定する |
| [<img src="../assets/icons/constraints.png" alt="Constraints" width="32">](constraints.md) | [Constraints](constraints.md) | 選択した要素に使える幾何拘束をまとめて指定する |
| [<img src="../assets/icons/trim.png" alt="Quick Trim" width="32">](trim.md) | [Quick Trim](trim.md) | 交点で区切られた区間を取り除く |
| [<img src="../assets/icons/construction.png" alt="Standard / Construction" width="32">](sketcher.md#補助線と表示設定) | [Standard / Construction](sketcher.md#補助線と表示設定) | 加工用の輪郭と補助図形を切り替える |
| [<img src="../assets/icons/numeric.png" alt="Numeric Input" width="32">](sketcher.md) | [Numeric Input](sketcher.md) | 座標、長さ、直径などを入力する。N でも開く |
| [<img src="../assets/icons/exit.png" alt="Exit Sketcher" width="32">](sketcher.md#スケッチを終了して3dに戻る) | [Exit Sketcher](sketcher.md#スケッチを終了して3dに戻る) | スケッチを確定し、3D に戻る |
| [<img src="../assets/icons/cancel.png" alt="Cancel Sketch" width="32">](sketcher.md#スケッチを終了して3dに戻る) | [Cancel Sketch](sketcher.md#スケッチを終了して3dに戻る) | 今回のスケッチ編集全体を取り消す |

## スケッチの設定 · 下部ツールバー

| アイコン | 画面上の名前 | 操作 |
|:---:|---|---|
| [<img src="../assets/icons/grid.png" alt="Grid" width="32">](sketcher.md#補助線と表示設定) | [Grid](sketcher.md#補助線と表示設定) | グリッドの表示と吸着を切り替える |
| [<img src="../assets/icons/auto-constraints.png" alt="Auto Constraints" width="32">](sketcher.md#補助線と表示設定) | [Auto Constraints](sketcher.md#補助線と表示設定) | 作図時の自動拘束を切り替える |
| [<img src="../assets/icons/show-constraints.png" alt="Show Constraints" width="32">](constraints.md) | [Show Constraints](constraints.md) | 拘束記号を表示・非表示にする |
| [<img src="../assets/icons/show-dimensions.png" alt="Show Dimensions" width="32">](dimensions.md) | [Show Dimensions](dimensions.md) | 寸法表示を切り替える |

## 計測する · 下部ツールバー

| アイコン | 画面上の名前 | 操作 |
|:---:|---|---|
| [<img src="../assets/icons/measure-between.png" alt="Measure Between" width="32">](measure.md) | [Measure Between](measure.md) | 定規で2要素間の距離と角度を測る |
| [<img src="../assets/icons/measure-item.png" alt="Measure Item" width="32">](measure.md#measure-item) | [Measure Item](measure.md#measure-item) | ノギスで半径、長さ、面積、座標を調べる |
| [<img src="../assets/icons/measure-inertia.png" alt="Measure Inertia" width="32">](measure.md#measure-inertia) | [Measure Inertia](measure.md#measure-inertia) | 分銅で体積、質量、重心、慣性を調べる |
| [<img src="../assets/icons/apply-material.png" alt="Apply Material" width="32">](materials.md) | [Apply Material](materials.md) | Part 全体に材料を指定し、質量・慣性の計測に反映する |

## 視点を変える · View

| アイコン | 画面上の名前 | 操作 |
|:---:|---|---|
| [<img src="../assets/icons/fit-all.png" alt="Fit All" width="32">](navigation.md) | [Fit All](navigation.md) | 向きを保って全体を表示する |
| [<img src="../assets/icons/record_video.png" alt="Record Video" width="32">](video.md) | [Record Video](video.md) | 手動で操作を録画する、構図と時刻を登録して動画を書き出す（開発版） |
| [<img src="../assets/icons/normal-view.png" alt="Normal View" width="32">](navigation.md#sketcherで視点を変える) | [Normal View](navigation.md#sketcherで視点を変える) | Sketcher で作図面に正対する |
| [<img src="../assets/icons/isometric.png" alt="Isometric" width="32">](navigation.md#標準視点に戻す) | [Isometric](navigation.md#標準視点に戻す) | 等角投影にする |
| [<img src="../assets/icons/front.png" alt="Front" width="32">](navigation.md#標準視点に戻す) | [Front](navigation.md#標準視点に戻す) | 正面から見る |
| [<img src="../assets/icons/back.png" alt="Back" width="32">](navigation.md#標準視点に戻す) | [Back](navigation.md#標準視点に戻す) | 背面から見る |
| [<img src="../assets/icons/left.png" alt="Left" width="32">](navigation.md#標準視点に戻す) | [Left](navigation.md#標準視点に戻す) | 左側面を見る |
| [<img src="../assets/icons/right.png" alt="Right" width="32">](navigation.md#標準視点に戻す) | [Right](navigation.md#標準視点に戻す) | 右側面を見る |
| [<img src="../assets/icons/top.png" alt="Top" width="32">](navigation.md#標準視点に戻す) | [Top](navigation.md#標準視点に戻す) | 上面を見る |
| [<img src="../assets/icons/bottom.png" alt="Bottom" width="32">](navigation.md#標準視点に戻す) | [Bottom](navigation.md#標準視点に戻す) | 下面を見る |

## 表示スタイル · View Mode

| アイコン | 画面上の名前 | 操作 |
|:---:|---|---|
| [<img src="../assets/icons/shading-with-edges.png" alt="Shading with Edges" width="32">](appearance.md) | [Shading with Edges](appearance.md) | 面とエッジを表示する |
| [<img src="../assets/icons/shading.png" alt="Shading" width="32">](appearance.md) | [Shading](appearance.md) | 面だけを塗る |
| [<img src="../assets/icons/soft-edges.png" alt="Soft Edges" width="32">](appearance.md) | [Soft Edges](appearance.md) | 全体の線を細く淡くする |
| [<img src="../assets/icons/half-visible-smooth-edges.png" alt="Half Visible Smooth Edges" width="32">](appearance.md) | [Half Visible Smooth Edges](appearance.md) | 滑らかなつなぎ目を淡くする |
| [<img src="../assets/icons/shading-without-smooth-edges.png" alt="Shading without Smooth Edges" width="32">](appearance.md) | [Shading without Smooth Edges](appearance.md) | 滑らかなつなぎ目を隠す |
| [<img src="../assets/icons/shading-with-hidden-edges.png" alt="Shading with Hidden Edges" width="32">](appearance.md) | [Shading with Hidden Edges](appearance.md) | 奥の線を破線で表示する |
| [<img src="../assets/icons/wireframe.png" alt="Wireframe" width="32">](appearance.md) | [Wireframe](appearance.md) | 面を塗らず、背面まで線で表示する |

## 子ウィンドウを並べる · Windowed Mode

| アイコン | 画面上の名前 | 操作 |
|:---:|---|---|
| [<img src="../assets/icons/tile.png" alt="Tile" width="32">](windows.md) | [Tile](windows.md) | 格子状に整列する |
| [<img src="../assets/icons/horizontal.png" alt="Horizontal" width="32">](windows.md) | [Horizontal](windows.md) | 横一列に並べる |
| [<img src="../assets/icons/vertical.png" alt="Vertical" width="32">](windows.md) | [Vertical](windows.md) | 縦一列に並べる |

[← ショートカット](shortcuts.md) · [操作マニュアル](../README.md) · [4穴プレートを作る →](tutorial.md)
