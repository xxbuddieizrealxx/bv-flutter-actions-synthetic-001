import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

Future<Map<String, dynamic>> runChild(String operation) async {
  final child = await Process.start('/input/python/bin/python3.12',
      ['-I', '-B', '/input/runtime.py', operation],
      includeParentEnvironment: false,
      environment: {'HOME': '/work', 'TMPDIR': '/work/tmp', 'LANG': 'C.UTF-8'});
  final output = child.stdout.transform(utf8.decoder).join();
  final errors = child.stderr.drain<void>();
  final status = await child.exitCode;
  await errors;
  expect(status, 0);
  return jsonDecode(await output) as Map<String, dynamic>;
}

void main() {
  test('Flutter launches and restarts the fixed SQLite child', () async {
    const source = '2026-05-05 10:34:17 '
        'c88b22011a54b4f6fbd149e9f8e4de77658ce58143a1af0e3785e4e6475127e9';
    for (final operation in ['write', 'reopen']) {
      final result = await runChild(operation);
      expect(result, {
        'sqlite': '3.53.1',
        'source': source,
        'witness': 'committed',
        'no_route': true,
        'enospc': operation == 'reopen',
      });
    }
  });
}
