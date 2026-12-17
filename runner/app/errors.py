class PolicyError(Exception):
    """ワークフローを実行せずに拒否する理由。API は 422 と detail で返す。"""

    def __init__(self, detail: str, reference: str = ""):
        super().__init__(detail)
        self.detail = detail
        self.reference = reference


class UpstreamError(Exception):
    """Git サーバー・レジストリに到達できない、または想定外の応答（拒否とは区別する）。"""
