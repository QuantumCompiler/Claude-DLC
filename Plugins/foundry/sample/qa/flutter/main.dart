import 'package:flutter/material.dart';

// Add --dart-define=FORCE_SEMANTICS=true to force the accessibility tree on.
const forceSemantics = bool.fromEnvironment('FORCE_SEMANTICS');

void main() {
  runApp(const App());
  if (forceSemantics) {
    WidgetsBinding.instance.ensureSemantics();
  }
}

class App extends StatelessWidget {
  const App({super.key});
  @override
  Widget build(BuildContext context) =>
      const MaterialApp(home: Home(), debugShowCheckedModeBanner: false);
}

class Home extends StatefulWidget {
  const Home({super.key});
  @override
  State<Home> createState() => _HomeState();
}

class _HomeState extends State<Home> {
  final name = TextEditingController();
  String greeting = 'Nobody yet';
  int count = 0;
  bool on = false;
  String last = 'none';

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Flutter check'), actions: [
        IconButton(
            tooltip: 'Labelled icon',
            icon: const Icon(Icons.star),
            onPressed: () => setState(() => last = 'star')),
        IconButton(
            icon: const Icon(Icons.delete),
            onPressed: () => setState(() => last = 'bin')),
      ]),
      body: ListView(padding: const EdgeInsets.all(16), children: [
        TextField(
            controller: name,
            decoration: const InputDecoration(labelText: 'Your name')),
        ElevatedButton(
            onPressed: () => setState(() => greeting = 'Hello ${name.text}'),
            child: const Text('Greet')),
        Text(greeting),
        Text('Count $count'),
        TextButton(
            onPressed: () => setState(() => count++), child: const Text('Add one')),
        SwitchListTile(
            title: const Text('Updates'),
            value: on,
            onChanged: (v) => setState(() => on = v)),
        GestureDetector(
            onTap: () => setState(() => last = 'bare'),
            child: Container(height: 40, color: Colors.amber, child: const Text('Bare gesture box'))),
        Semantics(
            identifier: null,
            child: GestureDetector(
                onTap: () => setState(() => last = 'blank'),
                child: Container(height: 40, color: Colors.teal))),
        CustomPaint(size: const Size(200, 40), painter: Painted()),
        Text('Last: $last'),
        ElevatedButton(
            onPressed: () => showDialog(
                context: context,
                builder: (c) => AlertDialog(
                        title: const Text('A dialog'),
                        actions: [
                          TextButton(
                              onPressed: () => Navigator.pop(c),
                              child: const Text('Close'))
                        ])),
            child: const Text('Open dialog')),
        for (var i = 1; i <= 30; i++) ListTile(title: Text('Row $i')),
      ]),
    );
  }
}

class Painted extends CustomPainter {
  @override
  void paint(Canvas canvas, Size size) {
    final p = TextPainter(
        text: const TextSpan(
            text: 'Painted words', style: TextStyle(color: Colors.black, fontSize: 18)),
        textDirection: TextDirection.ltr)
      ..layout();
    p.paint(canvas, Offset.zero);
  }

  @override
  bool shouldRepaint(covariant CustomPainter oldDelegate) => false;
}
