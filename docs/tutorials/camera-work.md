[WATCAD の導入](../../README.md#インストール) · [チュートリアル一覧](README.md) · [録画の操作マニュアル](../manual/video.md)

# V01　カメラワークで設計と解析を見せる

**入門｜Utilities（その他便利機能）**　組立の形を見せるには、カメラをぐるりと回してみましょう。羽根やピストンの動きを見せる練習では、まずカメラを固定します。**Utilities** の完成例では、同じ動きにゆっくりとしたカメラ移動を加えた映像も確認できます。最後に、梁のたわみを拡大して撮影します。

> [!IMPORTANT]
> [開発版の WATCAD を起動](../development/build.md#cadワークベンチを開く)してください。公開版 0.1.0 には録画機能がありません。同梱の作例を使うので、作図や解析を一から行う必要はありません。

## 完成例を再生する

1. **Help → Samples** を開き、**Markdown** の下の **Utilities** までスクロールします。
2. **Fan Camera Paths** をクリックします。ツリーの **Camera Paths** が開き、**Fan spin** が選ばれます。
3. **Fan spin** をダブルクリックします。**Preview** を押すと、羽根が 0.6 倍速で回転し、カメラがファンに近づきます。再計算も MP4 の保存も必要ありません。
4. パネルを閉じ、今度は **Fan real time** をダブルクリックして **Preview** を押します。羽根の回転数を変えずに再生速度の違いを比べられます。
5. 動画に残す場合は **Run** を押し、保存先に新しい MP4 名を指定します。設定を変えて試す場合はツリーで経路を右クリックし、**Duplicate** で複製してから編集します。

| **Utilities** の完成例 | **Camera Paths** の中身 | 確認できる動き |
|---|---|---|
| **Fan Overview** | Fan overview | 組立に近づき、1 秒静止してから 60° 周回 |
| **Fan Camera Paths** | Fan spin ／ Fan real time | 斜め軸のファンを 0.6 倍速（30 fps）と等速（50 fps）で比較 |
| **Crank Camera Path** | Piston travel | クランクの回転とピストンの往復を 0.6 倍速で再生 |
| **Beam Camera Paths** | Beam setup ／ Beam mesh ／ Beam deflection | 固定端と荷重、要素分割、変形倍率が 0 倍から 20 倍になる変位図 |

<a href="../assets/tutorials/video/camera-tree.png"><img src="../assets/tutorials/video/camera-tree.png" width="760" alt="Beam Camera Paths を開いた直後。左の Camera Paths に梁の経路が 3 本並び、Beam setup が選択されている"></a>

## 自分で経路を作る

ここからは、経路を登録する前の作例を使います。下表の **Parts**、**Products**、**Simulation** から開いてください。手動録画ではカメラ経路を保存しないため、羽根の拡大は操作しながら練習します。

| この章で作る動画 | **Help → Samples** で選ぶ作例 | 見せたいもの |
|---|---|---|
| [羽根の拡大](#1羽根を手動で撮る) | Parts → Impeller | 3D ビューの一部分 |
| [組立の全景と側面](#2組立の周囲をカメラで回る) | Products → Cooling Fan Unit | 羽根とフレームの位置関係 |
| [羽根の連続回転](#3ファンを回す) | Simulation → Inclined Fan | 斜めの軸を中心に回る羽根車 |
| [クランクの回転と往復](#4ピストンの往復を撮る) | Simulation → Slider Crank | 回転から直線運動への変換 |
| [梁の静解析](#5梁のたわみを拡大する) | Simulation → Cantilever Bending | 荷重・メッシュ・変位の順に 3 本 |

練習用の基本設定は **1920 × 1080、30 fps、5 秒** です。1 本は 150 コマで、音声は入りません。等速のファンだけは 50 fps、250 コマです。保存先には作業用フォルダを用意します。コーデックはまず **H.264** を選び、使えない環境では **MPEG-4** を選んで再実行します。

## 1　羽根を手動で撮る

1. 白紙の画面で **Help → Samples → Parts → Impeller** をクリックします。ハブの周囲に羽根が 7 枚見えます。
2. 1 枚の羽根の付け根でマウスの中ボタンをクリックします。ここが回転中心になります。ホイールで少し拡大し、左ドラッグで羽根の厚みが見える向きにします。
3. 下段の <img src="../assets/icons/record_video.png" width="24" alt="Record Video"> **Record Video** をクリックし、**Manual → Source** で **Selected Region** を選びます。
4. **Select…** を押して、羽根の付け根とハブが入る横長の枠を左ドラッグで描きます。枠だけを選び直す場合は **Reselect…** を押します。
5. **MP4** 行で解像度、コーデック、fps、動画の長さを確認します。**Run** を押し、ファイル名を `blade.mp4` にして保存します。
6. **Recording** に変わったら、左ドラッグで少しずつ回します。最初と最後に 1 秒ずつ動きを止めると、角度の違いを見比べやすくなります。
7. **Saved** を確認してパネルを閉じ、動画を再生します。羽根が途中で枠から出たら、選ぶ範囲を広げるか、回転量を減らします。手動録画ではツリーに項目は増えません。

> [!TIP]
> ビュー全体なら **3D View** を使います。操作方法も見せるなら **WATCAD Window** を選び、撮影中にツリーの **CircularPattern.1** をダブルクリックして設定を見せ、**Cancel** で加工画面を閉じてみましょう。ツリーやクリック位置も記録されます。

## 2　組立の周囲をカメラで回る

**Help → Samples → Products → Cooling Fan Unit** を開きます。ここで動かすのはカメラだけです。部品は組み付けた位置に置いたまま、最初に全景を見せ、羽根に近づき、一呼吸おいて側面へ移ります。

1. ハブの中心を中クリックし、ファン全体と L 字ブラケットが収まるまでホイールを回します。左ドラッグで正面寄りの構図にします。
2. **Record Video → Camera Path** を開き、**Name** を `Fan overview` にします。表に **0 s** の構図が 1 行入っています。**Transition** は **Smooth** のままにします。
3. 3D ビューで少しズームし、ハブとフレームを大きく見せます。表の下の時刻を **2 s** にし、**Hold** を選んで **Add** を押します。
4. カメラを動かさず、時刻を **3 s** にします。**Orbit** を選び、軸 **Z**、角度 **60°** を指定して **Add** を押します。**MP4** 行の動画の長さは **5 s** のままです。
5. 表を次のように確認します。行を選んで時刻や角度だけを直すときは、**Keep pose** をオンにしてから **Update** を押します。オフのまま押すと現在の構図に入れ替わります。

| Time (s) | Transition | この行からの動き |
|---:|---|---|
| 0 | Smooth | 2 秒かけて全景からハブに近づく |
| 2 | Hold | 1 秒間静止する |
| 3 | Orbit 60° | 終了までの 2 秒で Z 軸の周りを 60° 回る |

<a href="../assets/tutorials/video/panel.png"><img width="478" alt="0 秒で全景、2 秒で拡大、3 秒から Z 軸まわりに 60 度周回する設定" src="../assets/tutorials/video/panel.png"></a>

6. **Scrub** のスライダーを右に移動し、途中でフレームが切れないかを調べます。**Preview** を押して動きの速さを見ます。反対側を見せたいときは、最終行の角度を **−60°** にして **Keep pose → Update** で反映します。
7. **Live View** に戻り、**OK** を押します。ツリーの **Camera Paths** の下に **Fan overview** ができます。
8. **Fan overview** を右クリックし、**Run…** で `assembly.mp4` を指定します。**Saved** と出たらパネルを閉じます。この方法なら同じ経路から何度でも撮り直せます。

## 3　ファンを回す

1. **Help → Samples → Simulation → Inclined Fan** を開きます。組立全体が傾いた作例です。ツリーで **Kinematics.1 · Up to date** を確認します。
2. 3D ビューを回し、ブラケットが静止していることも分かるように、全体が収まる構図にします。
3. **Record Video → Camera Path** を開き、**Name** に `Fan spin` と入力します。撮影対象が **Motion**、ケースが **Kinematics.1** であることを確認します。
4. **Playback** を **0.6×**、**Loop** をオンにします。カメラは最初の 1 行だけ、**Smooth** のままにします。機構の再生は撮影機能が行うので、手動で **Play** を押す必要はありません。
5. **Preview** を押します。フレームの四隅とブラケットが静止したまま、羽根だけが回ることを確認します。
6. **Run** を押し、`fan.mp4` を指定します。書き出し後にパネルを閉じ、ツリーで **Camera Paths → Fan spin** を確認します。

[![左上に再生速度を表示したファンのプレビュー](../assets/tutorials/video/fan.png)](../assets/tutorials/video/fan.mp4)

- [確認動画を見る · 斜め軸ファン（MP4・5 秒）](../assets/tutorials/video/fan.mp4)

この章の確認動画 5 本では、練習した動きに **Smooth** のカメラ移動を加えています。ファンの例にならうには、**Fan spin** をダブルクリックし、3D ビューで少し正面に回り込み、ハブが大きく見えるまで寄ります。時刻を **5 s** にし、**Add** で 2 行目を登録して **Preview** を試してください。

**なぜ 0.6 倍速にする？**　同梱の結果は 0.01 秒間隔です。30 fps で 0.6 倍速なら、動画の 1 コマごとに解析時刻が 0.02 秒ずつ進みます。保存済みの姿勢を 1 つおきに使えるため、補間や再計算が要りません。−120 rpm のファンは解析の 1 秒で 2 回転します。5 秒の動画では 3 秒分、計 6 回転します。

### 経路を保存して撮り直す

1. **File → Save** を選び、新しく作るフォルダ名を `FanMovie` にします。解析、組立、参照部品がまとめて保存されます。
2. タブを閉じ、**File → Open** で **`FanMovie/FanMovie.watSim`** を開きます。解析時に登録した経路はこのファイルにあります。
3. **Camera Paths → Fan spin** を右クリックして **Duplicate** を選びます。複製した経路を右クリックし、**Rename** で `Fan real time` と名付けます。
4. **Fan real time** をダブルクリックします。**Playback** を **1×** にし、フレームレートを **50 fps** にします。**Preview** で等速の動きを確認し、**Run** で `fan-real-time.mp4` を書き出します。
5. パネルを閉じて文書を保存します。2 本の経路が残り、機構の回転数はどちらも −120 rpm のままです。

## 4　ピストンの往復を撮る

1. **Help → Samples → Simulation → Slider Crank** を開き、**Kinematics.1 · Up to date** を確認します。
2. クランクの回転面を正面から見ます。オレンジ色のクランクを左、青緑色のピストンを右に収め、さらにその右端に往復するための余白を残します。
3. **Record Video → Camera Path** を開き、**Name** を `Piston travel` にします。先ほどの等速の例と違い、今回は **30 fps**、**Playback 0.6×**、**Loop** オンです。構図は最初の 1 行だけにします。
4. **Scrub** を端から端まで動かし、クランクのピンが最も左に来るときと、ピストンが右端で折り返すときに見切れないか確かめます。修正する場合は **Live View** に戻ってズームを調整し、0 秒の行を選んで **Keep pose** をオフにして **Update** を押します。
5. **Preview** でクランクが回る間にピストンが往復する様子を確認し、**Run** で `crank.mp4` を書き出します。終了後はパネルを閉じます。

[![左のクランクと右のピストンが同時に見える構図](../assets/tutorials/video/crank.png)](../assets/tutorials/video/crank.mp4)

- [確認動画を見る · スライダークランク（MP4・5 秒）](../assets/tutorials/video/crank.mp4)

60 rpm のクランクは 1 秒で 1 回転するので、動画では 3 往復します。0.02 秒おきにコマを選ぶと、ちょうど折り返す 0.25 秒と 0.75 秒は動画に含まれません。正確なストロークは [S05 のコマ送り](simulation-slider-crank.md#ストロークを確かめる) で調べられます。

## 5　梁のたわみを拡大する

同じ向きで **Setup**、**Mesh**、**Results** を 1 本ずつ撮影します。見比べやすいように、途中でカメラを動かさず、結果だけを変えます。

1. **Help → Samples → Simulation → Cantilever Bending** を開きます。ツリーの **Beam · 100 N** をダブルクリックします。
2. 右上で **Setup** を選びます。固定端と荷重が見える構図にして、変形する先端の下に少し余白を残します。
3. **Record Video → Camera Path** で **Name** を `Beam setup` にします。**Run** で `beam-setup.mp4` を指定します。完了後、パネルを閉じます。
4. 右上で **Mesh** に切り替えます。同じように **Record Video → Camera Path** から `Beam mesh` という名前で `beam-mesh.mp4` を作り、パネルを閉じます。

[![両端の条件と要素分割。変位図を表示する前にメッシュの細かさを確認する](../assets/tutorials/analysis-cantilever/mesh.png)](../assets/tutorials/analysis-cantilever/mesh.png)

- [確認動画を見る · 固定端と分布力（MP4・5 秒）](../assets/tutorials/video/setup.mp4)
- [確認動画を見る · メッシュと荷重位置（MP4・5 秒）](../assets/tutorials/video/mesh.mp4)

5. 右上で **Results** を選びます。結果を **Uz [mm]**、**Deformation scale** を **20** にし、**Show Undeformed Shape** をオンにします。
6. **Record Video → Camera Path** を開き、**Name** に `Beam deflection` と入力します。0 秒の行を選び、表の下の倍率を **0×** にします。**Smooth** のまま **Keep pose** をオンにし、**Update** を押します。
7. 時刻を **4 s**、倍率を **20×** にし、**Hold** を選んで **Add** を押します。表の **Scale** が上から **0×、20×** になったことを確認します。
8. **Preview** を押します。元の梁に重なった状態から 4 秒かけて変形が大きく見えるようになり、最後の 1 秒はそのまま止まります。色の凡例と倍率を確認して **Run** で `beam.mp4` を書き出します。

[![静解析の変形を約 15 倍に拡大した途中のコマ。白い輪郭が元の形、青い端が下がった部分](../assets/tutorials/video/beam.png)](../assets/tutorials/video/beam.mp4)

- [確認動画を見る · 片持ち梁の変位（MP4・5 秒）](../assets/tutorials/video/beam.mp4)

> [!NOTE]
> この 5 秒は映像の長さです。荷重は 100 N で一定です。先端中央の変位は [S01 の Probe](analysis-cantilever.md#先端の変位を読む) で読んだ約 **−0.776 mm** のままです。図形の表示倍率だけを 0 倍から 20 倍に変えました。

**ここまでで完成**　MP4 を開いて、固定部が動いていないか、ピストンの往復が見切れていないか、梁の結果の種類と単位が読めるかを確認します。経路も渡す場合は元の文書を保存し、[参照ファイルを含めて](../file-structure.md)共有してください。

---

[録画の設定とトラブル対処](../manual/video.md) · [チュートリアル一覧](README.md) · [WATCAD トップ](../../README.md)
