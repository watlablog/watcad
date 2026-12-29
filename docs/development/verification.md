[← テストと計測](testing.md) · [開発者向けガイド](README.md) · [操作マニュアル](../README.md)

# 開発・検証記録 M0〜M29

各記録は検証時点の仕様、測定値、操作手順を残したものです。リンク先は従来どおり `docs/m番号-verification.md` です。
画面や操作は段階ごとに変わっています。現行版で操作を試す場合は [マニュアル](../README.md) を使ってください。
記録中のコマンドには実画面を使うものや出力を更新するものがあります。再現前に現在の [テスト方針](testing-policy.md) と [実行手順](testing.md) を確認してください。

## 目的別に探す

| 調べたいこと | 関連する記録 |
|---|---|
| SMLib の準備、形状の検査、計測 | [M0](../m0-verification.md) · [M1](../m1-verification.md) · [M28](../m28-verification.md) · [M29](../m29-verification.md) |
| 3D 操作、選択、パレット、外観 | [M2](../m2-verification.md) · [M7](../m7-verification.md) · [M9](../m9-verification.md) · [M10](../m10-verification.md) · [M17](../m17-verification.md) · [M18](../m18-verification.md) · [M20](../m20-verification.md) |
| スケッチ、拘束、トリム、ドラッグ | [M4](../m4-verification.md) · [M5](../m5-verification.md) · [M11](../m11-verification.md) · [M12](../m12-verification.md) · [M13](../m13-verification.md) · [M14](../m14-verification.md) · [M15](../m15-verification.md) · [M16](../m16-verification.md) |
| 押し出し、回転、Body、依存関係 | [M3](../m3-verification.md) · [M6](../m6-verification.md) · [M8](../m8-verification.md) · [M26](../m26-verification.md) · [M27](../m27-verification.md) |
| 面取り、フィレット、再計算 | [M19](../m19-verification.md) · [M21](../m21-verification.md) · [M22](../m22-verification.md) · [M23](../m23-verification.md) |
| ファイル形式と複数文書 | [M24](../m24-verification.md) · [M25](../m25-verification.md) · [M26](../m26-verification.md) · [M27](../m27-verification.md) |

## 開発順に読む

| 記録 | 検証した内容 |
|---|---|
| [M0](../m0-verification.md) | 公式ソースの固定、premake 取得の経緯、Apple Silicon での CMake ビルドと CTest |
| [M1](../m1-verification.md) | Python 接続、穴数の異なる3形状、BRep の保存復元、計測レポート |
| [M2](../m2-verification.md) | Qt / VTK による 3D ビューア、面・辺の選択とカメラ操作 |
| [M3](../m3-verification.md) | Sketcher と Part Design、Pad / Pocket / Shaft / Groove の作成と再編集 |
| [M4](../m4-verification.md) | 作図、寸法、幾何拘束、円弧とトリム |
| [M5](../m5-verification.md) | 作図プレビュー、スナップ、3D に戻った後のスケッチ表示 |
| [M6](../m6-verification.md) | 押し出し方向、回転軸、グローバル軸と形状参照 |
| [M7](../m7-verification.md) | マウス操作、作図、加工中の視覚ガイド |
| [M8](../m8-verification.md) | 複数 Body、作図先、Parents/Children、削除時の依存解決 |
| [M9](../m9-verification.md) | All の優先順位、3D 頂点、フィルター |
| [M10](../m10-verification.md) | Part Design の展開式パレット |
| [M11](../m11-verification.md) | 傾いたスケッチ面の操作、ソリッド越しの表示、寸法線 |
| [M12](../m12-verification.md) | 参考寸法、統合拘束、3D 投影参照、要素別の外観 |
| [M13](../m13-verification.md) | 下部ツールバー、複数選択、対称拘束、外観の一括解除 |
| [M14](../m14-verification.md) | 選択順と既存拘束の優先順位 |
| [M15](../m15-verification.md) | 位置と向きで拘束を満たせるときの寸法維持 |
| [M16](../m16-verification.md) | 円の中心を動かす操作と円周からサイズを変える操作 |
| [M17](../m17-verification.md) | アイコン本体からの起動、直近のコマンドの記憶 |
| [M18](../m18-verification.md) | 面単位の透明度、7つの表示スタイルと標準視点 |
| [M19](../m19-verification.md) | Edge Fillet、Chamfer、接線伝播、寸法の向き |
| [M20](../m20-verification.md) | 複数種類の 3D 選択と加工開始時の引き継ぎ |
| [M21](../m21-verification.md) | 同半径フィレットの再構築と条件変更案の検証 |
| [M22](../m22-verification.md) | 上面・側面・縦辺への連続加工と Warning / Error の区別 |
| [M23](../m23-verification.md) | 縦辺から下面全周へ続けるフィレット、穴の縁と角の処理 |
| [M24](../m24-verification.md) | .watPart の形式、部品 ID、保存、再計算、再編集。[作例ファイル](../m24/Plate%20R1.watPart) |
| [M25](../m25-verification.md) | 複数ファイルの読込・保存、タブと子ウィンドウ、共通設定 |
| [M26](../m26-verification.md) | Bodyのコピー、独立ソリッド、参照の固定と修復、修復待ちの履歴の保存 |
| [M27](../m27-verification.md) | 6種類のブーリアン演算、工具の再編集、複数ソリッドと空洞、形式3 |
| [M28](../m28-verification.md) | 距離・角度、単一要素の寸法、質量・慣性、計測結果の保存と追従、形式4。[作例ファイル](../m28/Measures.watPart) |
| [M29](../m29-verification.md) | Measure Between の応答時間、実形状の再利用、タブ切替・Undo・復元時の照合 |

[← テストと計測](testing.md) · [開発者向けガイド](README.md) · [操作マニュアル](../README.md)
