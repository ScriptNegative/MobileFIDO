"""Exercise the module packager without a device, APK signer or signing key."""

import importlib.util
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import zipfile


ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location(
    "packager_validation", ROOT / "native-tools/build_native_module.py")
BUILDER = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(BUILDER)


class PackagerValidationTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = Path(temporary.name)
        self.apk = directory / "helper.apk"
        self.apk.write_bytes(b"first build")
        self.output = directory / "module.zip"

        # An inert byte fixture that passes the packager's architecture check.
        binary = bytearray(4096)
        binary[:6] = b"\x7fELF\x02\x01"
        binary[18:20] = (183).to_bytes(2, "little")
        linker = b"/system/bin/linker64"
        binary[64:64 + len(linker)] = linker
        binary_path = directory / "native-responder"
        binary_path.write_bytes(binary)
        inputs = patch.multiple(BUILDER, APK=self.apk, BINARY=binary_path)
        inputs.start()
        self.addCleanup(inputs.stop)

    def test_build_verifies_the_same_apk_bytes_it_puts_in_the_zip(self):
        checked = []

        def verify(snapshot):
            self.apk.write_bytes(b"next build")
            checked.append(snapshot.read_bytes())
            return BUILDER.SIGNER_SHA

        with patch.object(BUILDER, "verify_apk_signer", side_effect=verify) as signer:
            output, digest = BUILDER.build(self.output)
        signer.assert_called_once()
        self.assertEqual(self.apk.read_bytes(), b"next build")
        self.assertEqual(digest, BUILDER.sha(output.read_bytes()))
        with zipfile.ZipFile(output) as bundle:
            packaged = bundle.read("payload/helper.apk")
            self.assertEqual(checked, [packaged])
            self.assertEqual(packaged, b"first build")
            provenance = json.loads(bundle.read("provenance.json"))
            self.assertEqual(provenance["appSha256"], BUILDER.sha(packaged))

    def test_unapproved_signer_preserves_previous_package(self):
        self.output.write_bytes(b"previous package")
        with patch.object(BUILDER, "verify_apk_signer", return_value="0" * 64):
            with self.assertRaisesRegex(ValueError, "pinned MobileFIDO release identity"):
                BUILDER.build(self.output)
        self.assertEqual(self.output.read_bytes(), b"previous package")


if __name__ == "__main__":
    unittest.main()
