"""
A request that fails gives its units back.

`RequiresFeature` counts before the view runs (permissions run before validation), so a request refused later
by validation, a conflict or an error would otherwise use up a unit. This middleware remembers the units taken
during the request and returns them when the response is a 4xx or 5xx or the view raises.
Outside a request (a websocket consumer, a task) nothing is tracked and nothing is given back.
"""
from . import entitlements as ent


class RefundOnFailureMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        taken: list = []
        token = ent._taken.set(taken)
        try:
            response = self.get_response(request)
        except BaseException:
            self._give_back(taken)
            raise
        finally:
            ent._taken.reset(token)
        if response.status_code >= 400:
            self._give_back(taken)
        return response

    @staticmethod
    def _give_back(taken: list) -> None:
        for subject, key, amount, period in taken:
            ent.refund(subject, key, amount, period)
        taken.clear()
