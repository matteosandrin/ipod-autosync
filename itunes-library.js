// Get or set the library that iTunes opens at launch.
//   osascript -l JavaScript itunes-library.js           -> path of the open .itl
//   osascript -l JavaScript itunes-library.js <file.itl> -> use this library at next launch
// Set the library only while iTunes is not running. iTunes writes its prefs when it quits.
ObjC.import("Foundation");

// iTunes keeps a bookmark to the .itl file and a bookmark to its folder.
var DB_KEY = "Database Location";
var DIR_KEY = "book:1:iTunes Library Location";

function prefs() {
	return $.NSUserDefaults.alloc.initWithSuiteName("com.apple.iTunes");
}

function bookmark(path) {
	var data = $.NSURL.fileURLWithPath(path).bookmarkDataWithOptionsIncludingResourceValuesForKeysRelativeToURLError(0, $(), $(), $());
	if (data.isNil()) throw new Error("cannot make a bookmark for " + path);
	return data;
}

function run(argv) {
	var d = prefs();
	if (argv.length === 0) {
		var data = d.dataForKey(DB_KEY);
		if (data.isNil()) return "";
		// 1 << 8 is NSURLBookmarkResolutionWithoutUI. JXA does not export the constant.
		var url = $.NSURL.URLByResolvingBookmarkDataOptionsRelativeToURLBookmarkDataIsStaleError(data, 1 << 8, $(), Ref(), $());
		return url.isNil() ? "" : url.path.js;
	}
	var itl = argv[0];
	if (!$.NSFileManager.defaultManager.fileExistsAtPath(itl)) throw new Error("no library at " + itl);
	d.setObjectForKey(bookmark(itl), DB_KEY);
	d.setObjectForKey(bookmark($(itl).stringByDeletingLastPathComponent.js), DIR_KEY);
	d.synchronize;
	return itl;
}
