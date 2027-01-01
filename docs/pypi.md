# WATCAD

**シミュレーションを軸に、CAD を再定義する。**

3D 部品を設計し、組立や静解析で検討し、設計判断の根拠を Python の計算と Markdown の技術レポートに残せます。静解析の対象は単一 Part の PartBody です。

## インストール

CPython 3.12 の新しい仮想環境を使います。初回の配布対象は Apple Silicon 搭載 Mac（macOS 14 以降）と Linux x86_64（glibc 2.34 以降）です。Linux ではデスクトップ環境と OpenGL、GLU、Qt のシステムライブラリも用意してください。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install watcad
watcad view
```

uv を使う場合は `uv venv --python 3.12`、`uv pip install watcad`、`.venv/bin/watcad view` の順に実行します。

**Help > Samples** から部品、組立、片持ち梁の解析例を開けます。通常の設計・解析は AI へのサインインなしで利用できます。Python Script は利用者の権限で実行されます。実行前に内容を確認してください。

- [導入とトラブルシューティング](https://github.com/watlablog/watcad/blob/main/docs/installation.md)
- [操作マニュアル](https://github.com/watlablog/watcad/blob/main/docs/README.md)
- [チュートリアル](https://github.com/watlablog/watcad/blob/main/docs/tutorials/README.md)
- [ライセンスと同梱物](https://github.com/watlablog/watcad/blob/main/THIRD_PARTY_NOTICES.md)
