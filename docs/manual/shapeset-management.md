[← 基準要素・3D 曲線・サーフェス](geometry.md) · [操作マニュアル](../README.md)

# ShapeSet の中身を整理する

**点・曲線・面と子の ShapeSet を同じ階層に並べられます。** ツリー上の順番や名前を変えても、形状の計算順序や参照先は変わりません。移動、グループ化、並べ替え、名前変更は、それぞれ 1 回の `Undo` で元に戻せます。

## 2 点と、それらを結ぶ直線をまとめる

1. `File > New Part` を選び、[Point](geometry.md#point-と-line-で穴中心に軸を立てる) の `Coordinates` で (0, 0, 0) と (30, 0, 0) を作ります。
2. `Line` の `Point-Point` でこの 2 点を結びます。
3. ツリーで `Point.1` を選び、⌘ または Control を押しながら `Point.2` と `Line.1` を追加選択します。
4. 選択した行を右クリックし、`Group into New ShapeSet` を選びます。3 要素が新しい ShapeSet に入り、下線で作図先を示します。
5. 新しい ShapeSet を 1 行だけ選択し、`F2` か右クリックの `Rename...` で「取付軸」と名付けます。点や線も同じ手順で改名できます。

```text
Part1
├─ XY plane
├─ YZ plane
├─ ZX plane
├─ PartBody
└─ ShapeSet.1
   └─ 取付軸
      ├─ Point.1
      ├─ Point.2
      └─ Line.1
```

「取付軸」を右クリックして `Remove ShapeSet` を選ぶと、3 要素を `ShapeSet.1` に戻して「取付軸」だけを解除します。解除した ShapeSet の色・透明度は、個別に指定済みの設定を優先して子に引き継ぎます。この操作は親が ShapeSet の場合に使えます。**配下の要素ごと消す場合は `Delete`** です。

## 移動と並べ替え

| 操作 | 結果 |
|---|---|
| ShapeSet の行の中央にドロップ | その中に移動。複数の行をまとめてドラッグできます。親と子を両方選んだ場合は入れ子を維持します。 |
| 点・曲線・面や子 ShapeSet の行の上端・下端にドロップ | 水色の挿入線の位置に並べます。展開した子 ShapeSet の下端では、その内容全体の下に線が出ます。 |
| 要素を右クリックして `Move to ShapeSet` | メニューから別の ShapeSet を指定します。 |
| ShapeSet を右クリックして `Reorder Children...` | 直下の行をドラッグ、または `Move Up` と `Move Down` で並べ、`OK` で確定します。 |
| ShapeSet を右クリックして `Auto Sort` | 元になる要素が利用先より先に並びます。例えば 2 点を結ぶ線は 2 点の後ろに移ります。 |

`Auto Sort` は子 ShapeSet をひとまとまりとして扱います。2 つの子 ShapeSet が互いの要素を参照し合い、どちらを先にしても条件を満たせない場合は、並びを維持して画面下部に理由を表示します。

点・曲線・面は常に ShapeSet に所属します。Body の下へ移す場合は、その Body を右クリックして `New ShapeSet` で入れ物を作るか、[ShapeSet ごと移動](bodies.md#ツリーの並び順)してください。

## 作図に使った親要素も移動する

移動先となる別の ShapeSet があれば、対象の行を右クリックして `Move with Parents...` が使えます。`Destination` を選び、移動範囲を切り替えて一覧と 3D の強調表示を確認します。

| 選択肢 | 例 |
|---|---|
| Selected elements only | 選択した直線だけ移動します。 |
| Move unshared parents | 直線の作成に使った点も移動します。別の曲線などからも使われる点は元の場所に残ります。 |
| Move all parents | ほかの要素から参照されている点も一緒に移動します。参照関係は残ります。 |

作成元をさかのぼって移動できるのは ShapeSet 内の幾何要素です。基準平面、スケッチ、ソリッドの加工履歴は元の場所に残ります。`OK` で一括確定し、`Cancel` で取り消せます。

## 必要なものだけ表示する

- `Hide` と `Show` は、個別に隠した要素の設定を保ったまま、ShapeSet 全体の表示を切り替えます。
- `Hide Components` は配下の行を個別に隠します。その後、必要な 1 行だけ右クリックして `Show` を選べます。
- `Show Components` は子 ShapeSet の中までまとめて再表示します。以前に個別に隠した要素も表示されます。

[断面・投影・曲線と面の加工 →](shape-operations.md) · [作図先を Body に戻す手順](geometry.md#shapeset-で整理する) · [保存と再読込](files.md)
