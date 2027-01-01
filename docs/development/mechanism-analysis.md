# Mechanism Analysis の設計と検証

[全体構想](../architecture.md) · [冷却ファンと Python で試す](../manual/kinematics.md) · [テスト方針](testing-policy.md)

**開発版では、組立を初期姿勢にして剛体の運動を計算できます。** Phase 1 で理論式と照合したソルバーを Phase 2 で Simulation に接続しました。Phase 3 では Product を参照する `.watSim` に機構と結果を保存し、3D 再生、Python Scripts、Markdown で利用できます。Phase 4 では [計算済みの 2 作例](../manual/kinematics.md#計算済みの例から始める) を追加しました。公開版 0.1.0 には含まれません。

## 構成と実装範囲

実線は今回の計算経路、破線は今後接続する機能です。動画制作とカメラ経路は独立した開発として扱います。

```mermaid
flowchart TD
    API[Python API] --> M[MechanismModel]
    Product[Product の確定配置] --> Source[ProductSource]
    Source --> Session[MechanismSession]
    GUI[Simulation] --> Session
    Session --> M
    Session --> Study
    AI[AI 操作] -.-> Spec[validate_intent / validate_spec]
    Spec --> Study[KinematicsStudy]
    M --> Study
    Study --> Adapter[NativeKinematics / Capabilities]
    Adapter --> Compiler[MechanismCompiler]
    Compiler --> Graph[CompiledMechanism]
    Graph --> K[位置補正・速度・加速度]
    K --> Result[KinematicsResult]
    CLI[watcad verify kinematics] --> API
    Result --> V[独立理論式と比較]
    V --> Report[HTML / JSON / CSV]
    Result --> Array[Python / NumPy]
    Result --> Summary[Calculation Summary]
    Result --> Sim[watSim・3D 再生]
    Sim --> Script[Python Scripts / Keep Results]
    Script --> Markdown[Markdown Documents]
    Result -.-> ID[Inverse Dynamics]
    M -.-> FD[Forward Dynamics]
    ID -.-> FEM[構造解析への荷重伝達]
```

| 段階 | 担当と確認項目 |
|---|---|
| 0 | [組立と保存先の整理](#文書との接続計画)。Product が確定姿勢を所有し、機構拘束は Simulation に置く |
| 1A | [モデル](../../src/watcad/sim/mechanism/model.py) と [座標変換](../../src/watcad/sim/mechanism/frames.py)。剛体、Ground、Marker、両端の参照と初期姿勢 |
| 1B | [ケースと駆動](../../src/watcad/sim/mechanism/cases.py)。開ループの順運動学、SI 変換、成分の未指定と 0 の区別 |
| 1C | [モデルの変換](../../src/watcad/sim/mechanism/compiler.py)、[数値計算](../../src/watcad/sim/mechanism/kinematics.py)、[診断](../../src/watcad/sim/mechanism/diagnostics.py)。切断位置を変えた等価性、分岐と特異点 |
| 1D | Gear、Rack and Pinion、Screw の符号、位相、伝達比 |
| 1E | [結果](../../src/watcad/sim/mechanism/results.py)。異軸の閉ループ、有限回転、移動座標系、複数自由度 |
| 1F | [標準機構](../../src/watcad/verification/mechanism/models.py) と [独立した理論式](../../src/watcad/verification/mechanism/analytical.py) を照合。Full の結果をレビューしてから GUI に進む |
| 2 | [Product と Simulation の連携](#文書との接続計画)、面・軸・点の選択、機構とケースの編集、診断、計算、結果の要約 |
| 3 | 保存・再読込、3D 再生、コマ送り、時刻別の数値、Python Scripts と Markdown への受け渡し |
| 4 | [斜め軸ファン](../tutorials/simulation-inclined-fan.md) と [スライダークランク](../tutorials/simulation-slider-crank.md) の計算済みサンプル、GUI チュートリアル、再計算と保存の検証 |

## 機構とケースの所有関係

- `MechanismModel` は固定された Ground と、剛体（`Body`）、評価座標系（`Marker`）、両端の Marker を結ぶ `Joint`、運動伝達式（`Coupling`）を ID で保持します。同じ Part の異なる配置には独立な `instance_id` を使います。質量、局所重心、慣性テンソルは任意です。未設定は `None`、指定されたゼロは数値です。
- `KinematicsStudy` は `model` と `mechanism_id` で機構を参照し、Drive、時間、最後の成功結果を持ちます。`duplicate()` は機構を共有し、Drive を新 ID で複製します。結果は再計算します。`model.duplicate()` で機構だけを独立に複製できます。
- ケース経由の変更には `edit_mechanism(mode="shared")` または `mode="fork"` を指定します。前者は全参照ケースに影響します。後者は機構内の ID を振り直し、両端 Marker、Coupling とケース側 Drive の参照を付け替え、元の配置 ID を維持します。変更は下書きで検査し、例外が出れば破棄します。共有は機構、専用化はケースの履歴で各 1 回の Undo／Redo です。
- 入力の照合には姿勢、配置 ID、各定義と参照、伝達式、有効な速度、時間設定を用います。名称、質量特性の変更は運動学を無効にしません。更新後は `Update Required`、計算失敗時は `Error` とし、最後の正常値を残します。中止、計算中の入力変更、途中までの結果では成功結果を置換しません。
- [受け渡し仕様](../../src/watcad/sim/mechanism/specification.py) の `to_spec()` は機構 1 件とケース 1 件の JSON 化可能な SI 入力です。`schema=1`、`kind="kinematics"`、`units="SI"` を要求します。`validate_spec()` は未知フィールド、ID 重複、欠落参照、不正な姿勢や入力を検査し、独立したモデルを復元します。計算は明示的な `solve()` で開始します。
- AI 操作の事前検査は `validate_intent(case, mechanism_id=..., mechanism_version=..., case_id=..., case_version=..., mode=...)` で対象 ID、両方の版、変更範囲を照合し、影響するケースの ID と名前を返します。実際の編集も同じモードを明示し、編集中に対象版や共有先が変われば再確認します。現在のチャットには機構操作を公開していません。

## 座標と運動の定義

右手系、列ベクトル、m・rad・s を用います。$T_{AB}$ は B の座標を A で表します。$T_{WC}=T_{WP}T_{PA}T_{AB}(q)T_{CB}^{-1}$ で親 P から子 C に伝えます。能動回転の積は右から作用し、軸への成分変換には転置を用います。正回転は右ねじです。

`origin_m` と `axis` は初期の世界座標です。両側の局所 Marker を同じ世界座標に置くと初期の関節座標はゼロになります。明示した `marker_a` と `marker_b` を使う場合は、両端が一致する基準姿勢からの許容変位を初期配置から計算します。許容自由度で説明できないずれは位置・角度と Joint 名を示して停止します。入力した配置は書き換えません。

| Joint | $n_q$ | $n_v$ | 利用可能な Drive 成分 |
|---|---:|---:|---|
| Rigid | 0 | 0 | なし |
| Revolute | 1 | 1 | rz |
| Prismatic | 1 | 1 | z |
| Cylindrical | 2 | 2 | z, rz |
| Universal | 2 | 2 | rx, ry。第 2 軸は第 1 軸に追従 |
| Spherical | 4 | 3 | rx, ry, rz を一括指定または全て未指定 |
| Free | 7 | 6 | x, y, z は個別。回転は Spherical と同じ |

$\dot q=N(q)v$ とし、速度空間で更新します。Universal は $R_x(q_1)R_y(q_2)$ です。関節速度の 2 成分と剛体の角速度ベクトルを区別します。Spherical と Free の回転は単位クォータニオン xyzw 順です。Joint Frame A 表示の一定角速度ベクトル $\omega$ を与えると、$R(t)=\exp([\omega]_\times(t-t_0))R_0$ です。出力時刻間でクォータニオンの符号をそろえます。累積回転数はスカラーの関節角で管理します。姿勢だけを粗く出力すると途中の周回数は復元できません。

`ConstantVelocity.evaluate` は初期からの増分、速度、加速度を返します。開始時刻からの増分は指定速度と経過時間の積です。角速度の一部だけを与える空間回転、位置に積分できない速度拘束、入力の不連続や速度跳躍は未対応です。将来の区分的な入力では区切りを内部時刻に追加し、微分不能点には片側値または未定義の表示が必要です。

運動伝達は軸の正方向を前提に、次の線形拘束を作ります。位相とオフセットも初期配置と照合します。

- Gear は $\theta_2=k\theta_1+\phi$。外歯は $k=-z_1/z_2$、内歯は $k=+z_1/z_2$。
- Rack and Pinion は $x=x_0+s r\theta$。Screw は $x=x_0+s p\theta/(2\pi)$。$s$ は ±1、$r$ はピッチ半径、$p$ は 1 回転のリードです。

## 解析と診断

Ground から幅優先で木を作り、木上の関節条件は順運動学で満たします。切断した関節にも元の座標を残し、両経路で得た位置差と相対回転の対数で 6 行の閉路条件を作ります。逆向きにたどる辺は変換を逆転し、Drive と Coupling は元の関節の正方向を保ちます。独立・従属成分は固定せず、速度空間の特異値分解（SVD）で拘束方向と零空間を分けます。

$$
\Phi=(\Phi_{loop},\Phi_{coupling},\Phi_{drive})=0,\qquad
J_v=\frac{\partial\Phi}{\partial q}N(q)
$$

$$
J_vv=-\Phi_t,\qquad J_v\dot v=-\dot J_vv-\frac{d}{dt}\Phi_t
$$

1. 開ループで各関節の位置が決まる場合は直接評価します。閉路は前ステップの速度と加速度から予測し、回転ベクトルの指数写像で姿勢を更新します。残差が減るステップで Newton 補正を最大 30 回行います。
2. 並進の代表長さには可動側 Marker の腕と関節間の初期変位の最大長を使い、該当長さがなければ 1 m とします。並進の行を長さで割り、並進の列には長さを掛けます。行ノルムが 1 を超える行を正規化し、最大特異値と 1 の大きい方に対して原則 $10^{-10}$ をランクの閾値とします。位置 $10^{-8}$ m、角度 $10^{-6}$ rad の各残差を確認し、速度・加速度の式も各行で検査します。
3. Jacobian と速度依存の加速度項は剛体変換を解析的に微分します。剛体上の点では $v_P=v_O+\omega\times r$、$a_P=a_O+\alpha\times r+\omega\times(\omega\times r)$ です。移動座標系では並進、回転、遠心項、コリオリ項を含めます。サンプル間の差分は理論式のテストで使います。
4. 駆動前後の自由度は各々 $n_v-\mathrm{rank}(J_m)$ と $n_v-\mathrm{rank}(J_a)$ です。初期の特異姿勢は近傍を機構拘束上に投影して判別します。冗長行が残っても整合すれば警告付きで続行します。矛盾や駆動不足は停止します。
5. 内部刻みは出力時刻と最大刻み、角速度から制限します。閉路では隣接する拘束行列の列空間の向き、条件数、補正の成否を監視します。特異点候補では $\Phi=0, J_a u=0, u^T u=1$ を満たす姿勢と時刻を区間内で探し、機構単体のランクも再確認します。この補助診断で数値微分を使います。分岐の継続を確認できない場合や収束しない場合は最大 12 回刻みを半減し、安全に続けられなければ停止します。

| 診断 | 確認すること |
|---|---|
| Ready | 初期姿勢と入力が整合。全時刻の成立は計算時に確認 |
| Under-driven | 残る自由度に入力または拘束を追加 |
| Redundant Constraint / Redundant Drive | 整合する重複。反力が一意に決まらない可能性あり |
| Inconsistent Constraint / Inconsistent Drive | 初期姿勢、ジョイント軸、位相、相反する入力を確認 |
| Mechanism Singularity | 機構のランク低下。姿勢と組立解を確認 |
| Drive Singularity | 機構は正則でも駆動軸で運動を定められない。別の入力を検討 |
| Disconnected Body / Missing Reference | Ground への接続と ID を確認 |
| Convergence Failure | 刻み、運動範囲、条件数を確認 |

**限界**　密行列を使う小規模機構向けの実装です。作業配列と出力履歴は各 256 MiB の見積もり上限を設け、内部時刻数は初期を含め 100 万までとします。メモリ実測の保証値ではありません。特異点探索は局所的で、1 刻みに複数の変化点がある任意の機構について全分岐を列挙する機能はありません。重要箇所では刻みを細かくして比較してください。

## 数値検証の判定

[検証手順](testing.md#機構解析の数値検証) で再現できます。全 16 モデルを実際の公開 API から構築し、理論式側ではソルバーを呼び出しません。各モデルの機構図、条件、式、全時刻の計算値と誤差を HTML と CSV で追えます。

| 標準問題 | 重点 |
|---|---|
| KIN-001〜003 | 等速直線、等速円運動、斜め軸ファン。速度ベクトルと向心加速度、累積角 |
| KIN-004〜005 | スライダークランクの両死点、四節リンクの交点の選択 |
| KIN-006〜009 | 平歯車、ラック＆ピニオン、ボールねじ、交差角 30° の自在継手の非等速伝達 |
| KIN-010〜014 | 異軸の多関節アーム、球面と Free の有限回転、円筒、移動座標系 |
| KIN-015〜016 | 共通クランクを持つ 2 閉路の異なる分岐、ピストン側からの逆駆動 |

Full は 1 秒あたりの内部最小分割数と出力分割数を (32, 32)、(64, 32)、(64, 64) に変えます。理論解との比較に加え、隣接条件の共通出力時刻でも同じ基準を適用します。Quick は (8, 8) の動作確認です。

- 位置は $10^{-8}$ m、角度は $10^{-6}$ rad。全内部ステップの拘束残差と、出力時刻の理論値との差の両方を判定します。
- 速度・加速度は各系列の $\max_t\|y-y_{ref}\|_2 / \max_t\|y_{ref}\|_2$ がそれぞれ 0.01%、0.1% 以下であることを要求します。全区間で理論値がゼロなら SI 単位で速度 $10^{-8}$、加速度 $10^{-7}$ の絶対誤差を使います。角速度と角加速度も同じ基準です。
- KIN-016 は 0〜0.75 秒の解を比較した上で 1 秒まで別途計算します。1 秒からのずれが $10^{-10}$ 秒以内で、直前までの刻みが正常、機構のランクを保ったまま全拘束のランクが落ちた場合に限り期待する診断として扱います。
- 標準 16 件の照合と、異常系・複製・切断変更・複数回転の pytest を分けて記録します。理論値との比較は Verification です。実測と比較する Validation は未実施です。

### Phase 1 の検証記録

2027 年 1 月 1 日の開発版で Full の全 16 モデル、各 3 条件が合格しました。実行環境は macOS arm64、Python 3.12.4、NumPy 2.5.5、SciPy 1.18.1 です。次の値は今回の標準問題での最大値です。

| 評価項目 | 実測した計算誤差 | 合格上限 |
|---|---:|---:|
| 位置拘束残差 | 3.73 × 10⁻¹⁴ m | 10⁻⁸ m |
| 角度拘束残差 | 6.12 × 10⁻¹⁴ rad | 10⁻⁶ rad |
| 速度・角速度の正規化誤差 | 1.92 × 10⁻¹¹ % | 0.01 % |
| 加速度・角加速度の正規化誤差 | 3.13 × 10⁻¹¹ % | 0.1 % |

KIN-004、005、009、015、016 の閉ループでは、互いに従属する拘束式があり `Redundant Constraint` を記録しました。運動を決める独立な式が足りている区間では、拘束残差と理論解の両方で結果を確認しました。KIN-016 の逆駆動は 3 条件とも 1 秒の死点で `Drive Singularity` を検出して停止しました。

## 文書との接続計画

### Phase 2 の実装

[MotionTab](../../src/watcad/sim/mechanism/workbench.py) は Product の 3D ビューを使い、Simulation への切替時に機構用の[ツリー](../../src/watcad/sim/mechanism/tree.py)と[ツール](../../src/watcad/sim/mechanism/tools.py)を表示します。Part の静解析には引き続き [SimulationDocument](../../src/watcad/sim/document.py) を使います。

```text
Simulation
├─ Reference Model · Cooling Fan Unit
├─ Mechanism.1
│  ├─ Rigid Bodies
│  ├─ Markers
│  ├─ Joints
│  └─ Couplings
└─ Kinematics.1
   ├─ Mechanism Reference · Mechanism.1
   ├─ Drives
   ├─ Calculation Settings
   └─ Results
```

1. **配置の取得**　[ProductSource](../../src/watcad/sim/mechanism/product.py) は更新待ち、仮配置、参照切れのある Product を受け付けません。[ProductDocument.world_poses](../../src/watcad/product.py) の確定姿勢と、外部 Product 内の相対姿勢を一度ずつ合成します。回転は [assembly.py](../../src/watcad/assembly.py) と同じ xyzw 順、並進は mm から m に変換します。ルート文書 ID と外部参照を含む配置・文書 ID の経路から配置を識別します。解析対象に選んだ 1 配置につき剛体を 1 件作成し、固定する部品は Ground と Rigid でつなぎます。組立拘束をジョイントに自動変換する処理はありません。
2. **形状参照**　[assemblyrefs.py](../../src/watcad/assemblyrefs.py) の永続参照を再利用し、面・軸・点を選んだ側の Marker と選択情報を結びます。再照合時は同じ配置の局所座標を基準にし、反対側を自動的に移してずれを解消する処理は行いません。参照消失や軸の反転は再指定を促し、該当機構の計算を止めます。組立姿勢と拘束が矛盾する場合は Check Mechanism の残差を手掛かりに Product の配置か Joint の定義を修正します。
3. **編集**　[MechanismSession](../../src/watcad/sim/mechanism/session.py) が機構とケースを ID で管理します。ケース経由で共有機構を変更するときは影響先を示し、編集の確定時に一度だけ共有更新か専用複製を選びます。参照が 1 件なら確認を省きます。機構ツリーからの直接編集は共有更新です。専用複製では Marker の形状参照と Drive の参照先を同じ ID 対応表で変換します。定義と参照の変更をまとめて Undo／Redo し、現在の Product で再照合します。結果配列は編集履歴から分離して保持します。
4. **計算と結果**　[Drive の設定](../../src/watcad/sim/mechanism/dialogs.py)では 6 成分のうち利用できる自由度だけを有効にし、単位切替時も SI 値を維持します。Run Kinematics は独立したケースのコピーを [SolveTask](../../src/watcad/sim/mechanism/display.py) に渡します。計算依頼と入力が一致した場合に限り結果を反映します。判定には機構、駆動、時刻条件、対象配置の姿勢と形状版、Marker の参照先を含めます。停止や失敗で前回の成功結果を失わず、古い値の閲覧時は状態を表示します。Calculation Summary は出力時刻における各剛体原点の変位・速度・加速度と角速度・角加速度の最大ノルムを示します。

### Phase 3 の実装

- **保存と復元**　[MotionDocument](../../src/watcad/sim/mechanism/document.py) が機構解析の文書を管理します。[.watSim 形式 7](../../src/watcad/sim/storage.py) は Product 参照と `kinematics` を明記し、従来の静解析には形式 1〜6 の処理を使います。[codec.py](../../src/watcad/sim/mechanism/codec.py) は機構を ID と版の組ごとに 1 回保存します。各ケースには Drive、時刻条件、計算時入力、参照の識別情報、ソルバー版、診断と最後に成功した結果が残ります。SI 単位の配列を分割圧縮し、復元時にサイズ、ダイジェスト、形状、時刻、姿勢を確認します。読込時にソルバーや保存コードは実行しません。
- **参照の保護**　[Save Management](../../src/watcad/saveplan.py) は解析から組立と部品をたどり、[一括保存](../../src/watcad/saveexec.py)で依存先から順に書き込みます。Save As では複製元と先で配置の経路・姿勢・部品の版を照合します。参照が切れた場合は元の Product を文書 ID で照合してから Marker を再評価します。カメラや表示色の変更は再計算理由に含みません。
- **結果の利用**　[Playback](../../src/watcad/sim/mechanism/playback.py) は組立の確定配置を維持して表示用の姿勢を更新します。[Python Scripts](../../src/watcad/pyscript/mechanism.py) は指定ケースの最新配列を読みます。Keep Results で残した値と図を [Markdown](../../src/watcad/reports/references.py) から参照できます。古い成功結果は保存したまま、再生と配列の利用を止めます。

### Phase 4 の実装

**Help → Samples → Simulation** に通常の運動学ソルバーで計算した 2 件を用意します。どちらも 0〜1 秒の 101 コマを保存し、回転ジョイントの軸を部品の円筒面に関連付けています。

- **Inclined Fan**　Cooling Fan Unit の 4 種の部品を使い、組立全体と固定条件を回転させた別の Product です。羽根車の原点は (10, 20, −30) mm、回転軸は (0, 3, 4) 方向です。−120 rpm で駆動し、半径 30 mm の点の位置、速度、向心加速度を円運動の理論式と比較します。
- **Slider Crank**　案内、クランク、連接棒、ピストンの 4 部品で構成します。クランク半径 50 mm、連接棒のピン間距離 200 mm、回転数 60 rpm です。駆動はクランクの 1 つだけです。ピストンの運動を KIN-004 の理論式と照合し、回転数を半分にしてもストロークは 100 mm であることを確認します。

[detach_motion](../../src/watcad/samples.py) は組立と部品の参照を確認し、別名保存と同じ配置の対応付けで、解析・組立・部品に新しい文書 ID を発行します。初回保存時はこの一式をまとめ、移動したフォルダからも計算済みの時刻歴を再開できることを検査します。

[サンプルの再生成手順](testing.md#機構解析のサンプルを更新する) · [計算と読込の検証](../../tests/test_mechanism_samples.py) · [再生と初回保存の検証](../../tests/test_mechanism_sample_open.py)

円筒面などから位置・方向を再取得するとき、同じ配置・種類・参照経路で、各成分の差が Marker の再構築許容差（絶対値 `1e-13`、位置は m）以内なら元の参照値を維持します。文書 ID、部品の改訂、配置の照合は引き続き行います。結果の再利用判定では入力の識別情報を厳密に比較します。

専用グラフ画面と AI チャットによる機構操作は別途検討します。

## 動力学への拡張

将来は質量、重心、重心まわりの慣性テンソルを Body Frame 基準で与え、必要ならケースごとに上書きします。運動方程式は $M(q)\dot v+h(q,v)=Q_{external}+Q_{actuator}+J_v^T\lambda$ を想定します。

- **Inverse Dynamics** は運動学の計算時入力、時間軸、閉路の整合性を確認し、外力・重力を含めて駆動力と反力を求めます。冗長拘束では反力が一意に定まらず、過駆動では負担の配分も必要です。
- **Forward Dynamics** は初期速度、力・トルクの Actuator、位置を規定する Drive を分離します。ばね、ダンパー、摩擦、接触と柔軟体は後続のモデルとして扱います。
- **構造解析への荷重伝達** では参照 Part、配置、作用点、時刻、座標系、面、力とモーメント、元ケースを保持します。分布後の合力・合モーメント、慣性力と支持条件の重複を確認します。機構から逆動力学、荷重、静解析・過渡解析の順に更新状態を伝えます。
- [SolverAdapter](../../src/watcad/sim/mechanism/adapters.py) の対応条件と共通結果を境界にします。MuJoCo、Exudyn などは、指定運動と制御入力の違い、閉路の残差、単位、反力、ライセンスを比較した上で採否を決めます。未対応条件の黙示的な置換は許可しません。
