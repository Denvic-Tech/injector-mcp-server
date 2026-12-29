from injector1c.application.use_cases import InjectorService


class Gateway:
    def call(self, route, body):
        return {"objects": [
            {"name": "Alpha", "type": "Catalog"},
            {"name": "Beta", "type": "Document"},
        ]}


def test_metadata_filter_supports_objects_key_and_type():
    service = InjectorService(Gateway())
    assert service.list_metadata(kind="document")["objects"] == [
        {"name": "Beta", "type": "Document"},
    ]


def test_unrecognized_metadata_response_is_unchanged():
    class OtherGateway:
        def call(self, route, body):
            return {"ok": True}

    service = InjectorService(OtherGateway())
    assert service.list_metadata(query="ignored") == {"ok": True}


def test_readiness_checks_methods_version_compatibility():
    class VersionGateway:
        def __init__(self, version):
            self.version = version

        def call(self, route, body):
            return {"status": "ready", "methodsVersion": self.version}

    ok = InjectorService(VersionGateway("1.5.4")).readiness()
    assert ok["compatible"] is True
    assert ok["expectedMethodsVersion"] == "1.5.4"

    mismatch = InjectorService(VersionGateway("1.5.3")).readiness()
    assert mismatch["compatible"] is False
    assert mismatch["expectedMethodsVersion"] == "1.5.4"
