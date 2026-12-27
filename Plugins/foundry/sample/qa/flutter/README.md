# The Flutter check's sample

`main.dart` is the app used to see what AXe reads in Flutter (ticket 116). To run it again, make an app with
`flutter create --offline --platforms=ios`, replace `lib/main.dart`, set the iOS deployment target to 15.0, commit it,
and give it the `[build]` commands `scripts/qa.py smoke` prints for a Flutter project.
