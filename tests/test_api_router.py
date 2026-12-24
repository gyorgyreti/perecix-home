"""The API's route table (api_router.py): matching, parameters, 404 / 405, registering."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from server.api_router import NoRoute, Router  # noqa: E402


def router():
    table = Router()
    table.route("GET", "/x/items", "All")(lambda ctx: "all")
    table.route("GET", "/x/items/{item_id}", "One")(lambda ctx, item_id: item_id)
    table.route("POST", "/x/items/{item_id}/{channel}/{capability}", "Command")(lambda ctx, **parts: parts)
    return table


class RouterTest(unittest.TestCase):
    def test_parameters_are_typed_and_decoded(self):
        route, parameters = router().match("POST", "/x/items/d-1/2/light%232")
        self.assertEqual(route.summary, "Command")
        self.assertEqual(parameters, {"item_id": "d-1", "channel": 2, "capability": "light#2"})
        self.assertEqual(router().match("get", "/x/items/Caf%C3%A9%20lamp")[1], {"item_id": "Café lamp"})
        self.assertEqual(router().match("POST", "/x/items/d-1/2867/enum")[1]["channel"], 2867, "a hub's child")

    def test_no_route_is_404_and_a_wrong_method_405(self):
        for method, path, status in (("GET", "/x/nope", 404), ("GET", "/x/items/a/b", 404),
                                     ("POST", "/x/items/d-1/x/light", 404), ("POST", "/x/items", 405),
                                     ("GET", "/x/items/d-1/1/light", 405), ("GET", "/x/items/", 404), ("POST", "/x/items/d-1/1234567/light", 404),
                                     ("GET", "/x/items/" + "a" * 161, 404)):
            with self.subTest(path=path):
                with self.assertRaises(NoRoute) as raised:
                    router().match(method, path)
                self.assertEqual(raised.exception.status, status)

    def test_scope_and_parameters_are_described(self):
        table = router()
        command = table.match("POST", "/x/items/a/1/switch")[0]
        self.assertEqual(command.scope, "control")
        self.assertEqual(table.match("GET", "/x/items")[0].scope, "read")
        self.assertEqual(command.parameters, [("item_id", {"type": "string"}), ("channel", {"type": "integer", "minimum": 1}),
                                              ("capability", {"type": "string"})])

    def test_a_route_is_registered_once(self):
        table = router()
        with self.assertRaises(ValueError):
            table.route("GET", "/x/items", "Again")(lambda ctx: None)
        with self.assertRaises(ValueError):
            table.route("GET", "/x/other", "Bad scope", scope="admin")(lambda ctx: None)


if __name__ == "__main__":
    unittest.main()
