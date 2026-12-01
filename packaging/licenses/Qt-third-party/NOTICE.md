# Qt 6.12.0 內含的第三方元件授權聲明

本檔由 `packaging/collect_qt_notices.py` 從 Qt 官方原始碼（https://github.com/qt/qtbase、https://github.com/qt/qtsvg、https://github.com/qt/qtimageformats，tag `v6.12.0`）的 `qt_attribution.json` 產生，請勿手改。授權全文在同資料夾、以元件 Id 命名的子資料夾，是原始檔的原樣內容。

收錄與否是依 Qt 的 QtUsage 說明、官方 Windows 套件的建置方式與對隨附 DLL 的檢查所做的判斷（理由見各元件），不是 Qt 公司的聲明。「收錄（未確認是否編入）」表示無法確認是否編入，為了不漏列仍附上。

## 收錄的元件

### D3D12 Memory Allocator（d3d12memoryallocator）

- 版本：v3.1.0
- 用途（QtUsage）：Memory management for the D3D12 backend of QRhi.
- 所在檔案：Qt6Gui.dll
- 授權：MIT（MIT License）
- 授權全文：`d3d12memoryallocator/LICENSE.txt`
- 收錄：QRhi 的 D3D12 後端（Windows）；字串：Qt6Gui.dll 有 D3D12MA

```
Copyright (c) 2019-2026 Advanced Micro Devices, Inc. All rights reserved.
```

### Vulkan Memory Allocator（vulkanmemoryallocator）

- 版本：3.3.0
- 用途（QtUsage）：Memory management for the Vulkan backend of QRhi.
- 所在檔案：Qt6Gui.dll
- 授權：MIT（MIT License）
- 授權全文：`vulkanmemoryallocator/LICENSE.txt`
- 收錄：QRhi 的 Vulkan 後端；字串：Qt6Gui.dll 有 vkCreateInstance 與 Vma

```
Copyright (c) 2017-2025 Advanced Micro Devices, Inc. All rights reserved.
```

### BLAKE2 (reference implementation)（blake2）

- 版本：ed1974ea83433eba7b2d95c5dcd9ac33cb847913
- 用途（QtUsage）：Used in Qt Core (QCryptographicHash).
- 所在檔案：Qt6Core.dll
- 授權：CC0-1.0 OR Apache-2.0（Creative Commons Zero v1.0 Universal or Apache License 2.0）
- 授權全文：`blake2/COPYING`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QCryptographicHash）

```
Copyright 2012, Samuel Neves <sneves@dei.uc.pt>
```

### Efficient Binary-Decimal and Decimal-Binary Conversion Routines for IEEE Doubles（doubleconversion）

- 版本：3.4.0
- 用途（QtUsage）：Used in Qt Core. Configure with -system-doubleconversion or -no-doubleconversion to avoid.
- 所在檔案：Qt6Core.dll
- 授權：BSD-3-Clause（BSD 3-clause "New" or "Revised" License）
- 授權全文：`doubleconversion/LICENSE`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附；Windows 沒有系統版可用（-system-doubleconversion 不適用）

```
Copyright 2006-2012, the V8 project authors
```

### Easing Equations by Robert Penner（easing）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt Core (QEasingCurve).
- 所在檔案：Qt6Core.dll
- 授權：BSD-3-Clause（BSD 3-clause "New" or "Revised" License）
- 授權全文：`easing/LICENSE`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QEasingCurve）

```
Copyright (c) 2001 Robert Penner
```

### Emoji Segmenter（emoji-segmenter）

- 版本：0.4.0
- 用途（QtUsage）：Used in QtGui for parsing complex emoji sequences. Can be configured using the -emojisegmenter option.
- 所在檔案：Qt6Gui.dll
- 授權：Apache-2.0（Apache License 2.0）
- 授權全文：`emoji-segmenter/Apache-2.0.txt`
- 收錄：QtUsage 寫明用在 Qt GUI，Qt6Gui.dll 有隨附；字串：Qt6Gui.dll 有 emojisegmenter

```
Copyright 2019 Google LLC
```

### Freetype 2（freetype）

- 版本：2.14.3
- 用途（QtUsage）：Optionally used in Qt GUI and platform plugins. Configure with -no-freetype, or -system-freetype to avoid.
- 所在檔案：Qt6Gui.dll
- 授權：FTL OR GPL-2.0-only（Freetype Project License or GNU General Public License v2.0 only）
- 授權全文：`freetype/LICENSE.txt`
- 收錄：官方 Windows 套件用 Qt 內附的 FreeType；字串：Qt6Gui.dll 有 FreeType font engine 與各字型驅動名稱

```
Copyright (c) 2007-2014 Adobe Systems Incorporated
Copyright (c) 2004-2026 Albert Chin-A-Young
Copyright (c) 2018-2026 Armin Hasitzka, David Turner, Robert Wilhelm, and Werner Lemberg
Copyright (c) 2000 Computing Research Labs, New Mexico State University
Copyright (c) 1996-2026 David Turner, Robert Wilhelm, Dominik Röttsches, and Werner Lemberg
Copyright (c) 2004-2026 David Turner, Robert Wilhelm, Werner Lemberg and George Williams
Copyright (c) 2022-2026 David Turner, Robert Wilhelm, Werner Lemberg, and Moazin Khatti
Copyright (c) 2008-2026 David Turner, Robert Wilhelm, Werner Lemberg, and suzuki toshiya
Copyright (c) 2003-2026 David Turner, Robert Wilhelm, and Werner Lemberg
Copyright (c) 2005-2026 David Turner
Copyright (c) 2007-2026 Derek Clegg and Michael Toftdal
Copyright (c) 2007 Dmitry Timoshkov for Codeweavers
Copyright (c) 2001-2015 Francesco Zappa Nardelli
Copyright (c) 2005, 2007, 2008, 2013 George Williams
Copyright (c) 2013-2026 Google, Inc. Google Author(s) Behdad Esfahbod and Stuart Gill
Copyright (c) 2013-2022 Google, Inc.
Copyright (c) 2003 Huw D M Davies for Codeweavers
Copyright (c) 2010-2026 Joel Klinghed
Copyright (c) 1996-2026 Just van Rossum, David Turner, Robert Wilhelm, and Werner Lemberg
Copyright (c) 2003-2026 Masatake YAMATO and Redhat K.K.
Copyright (c) 2004-2026 Masatake YAMATO, Redhat K.K, David Turner, Robert Wilhelm, and Werner Lemberg
Copyright (c) 2019-2026 Nikhil Ramakrishnan, David Turner, Robert Wilhelm, and Werner Lemberg
Copyright (c) 2009-2026 Oran Agra and Mickey Gabel
Copyright (c) 2007-2026 Rahul Bhalerao <rahul.bhalerao@redhat.com>
Copyright (c) 2002-2026 Roberto Alameda
Copyright (c) 2015-2026 Werner Lemberg
Copyright (c) 2004-2026 suzuki toshiya, Masatake YAMATO, Red Hat K.K., David Turner, Robert Wilhelm, and Werner Lemberg
Copyright (c) 2019 nyorain
Copyright (c) 2022-2026 David Turner, Robert Wilhelm, Werner Lemberg, George Williams, and Dominik Röttsches
Copyright (C) 2009, 2023  Red Hat, Inc.
```

### Freetype 2 - zlib（freetype-zlib）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Optionally used in Qt GUI and platform plugins. Configure with -no-freetype, or -system-freetype to avoid.
- 所在檔案：Qt6Gui.dll
- 授權：Zlib（zlib License）
- 授權全文：`freetype-zlib/ZLIB-LICENSE.txt`
- 收錄（未確認是否編入）：FreeType 的 gzip 模組（src/gzip）；無法從二進位檔確認是否編入

```
Copyright (C) 1995-2024 Jean-loup Gailly and Mark Adler
```

### Freetype 2 - Bitmap Distribution Format (BDF) support（freetype-bdf）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Optionally used in Qt GUI and platform plugins. Configure with -no-freetype, or -system-freetype to avoid.
- 所在檔案：Qt6Gui.dll
- 授權：MIT（MIT License）
- 授權全文：`freetype-bdf/BDF-LICENSE.txt`
- 收錄：FreeType 的 BDF 驅動；字串：Qt6Gui.dll 的字型驅動表有 bdf

```
Copyright (c) 2000 Computing Research Labs, New Mexico State University
Copyright (c) 2001-2014 Francesco Zappa Nardelli
```

### Freetype 2 - Portable Compiled Format (PCF) support（freetype-pcf）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Optionally used in Qt GUI and platform plugins. Configure with -no-freetype, or -system-freetype to avoid.
- 所在檔案：Qt6Gui.dll
- 授權：MIT AND MIT-open-group（MIT License and MIT Open Group variant）
- 授權全文：`freetype-pcf/PCF-LICENSE.txt`
- 收錄：FreeType 的 PCF 驅動；字串：Qt6Gui.dll 的字型驅動表有 pcf

```
Copyright (c) 2001, 2012 David Turner, Robert Wilhelm, and Werner Lemberg
Copyright (c) 2000-2014 Francesco Zappa Nardelli
Copyright (c) 1990, 1994, 1998 The Open Group
```

### HarfBuzz-NG（harfbuzz-ng）

- 版本：14.5.0
- 用途（QtUsage）：Optionally used in Qt GUI. Configure with -system-harfbuzz to force the use of the system library, or -qt-harfbuzz to link statically to the library that is bundled with your Qt version.
- 所在檔案：Qt6Gui.dll
- 授權：MIT（MIT License）
- 授權全文：`harfbuzz-ng/COPYING`
- 收錄：QtUsage 寫明用在 Qt GUI，Qt6Gui.dll 有隨附；官方 Windows 套件用 Qt 內附的 HarfBuzz；字串：Qt6Gui.dll 有 harfbuzz

```
Copyright © 2010-2022  Google, Inc.
Copyright © 2015-2020  Ebrahim Byagowi
Copyright © 2019,2020  Facebook, Inc.
Copyright © 2012,2015  Mozilla Foundation
Copyright © 2011  Codethink Limited
Copyright © 2008,2010  Nokia Corporation and/or its subsidiary(-ies)
Copyright © 2009  Keith Stribley
Copyright © 2011  Martin Hosken and SIL International
Copyright © 2007  Chris Wilson
Copyright © 2005,2006,2020,2021,2022,2023  Behdad Esfahbod
Copyright © 2004,2007,2008,2009,2010,2013,2021,2022,2023  Red Hat, Inc.
Copyright © 1998-2005  David Turner and Werner Lemberg
Copyright © 2016  Igalia S.L.
Copyright © 2022  Matthias Clasen
Copyright © 2018,2021  Khaled Hosny
Copyright © 2018,2019,2020  Adobe, Inc
Copyright © 2013-2015  Alexei Podtelezhnikov
```

### sRGB color profile icc file（icc-srgb-color-profile）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt Gui (Embedded into PDF/A-1b files generated by QPrinter/QPdfWriter).
- 所在檔案：Qt6Gui.dll
- 授權：LicenseRef-ICC-License（International Color Consortium License）
- 授權全文：`icc-srgb-color-profile/LICENSE.txt`
- 收錄：QtUsage 寫明用在 Qt GUI，Qt6Gui.dll 有隨附（QPdfWriter 的 PDF/A）；字串：Qt6Gui.dll 有 sRGB2014

```
Copyright International Color Consortium, 2015
```

### LibJPEG-turbo（libjpeg）

- 版本：3.2.0
- 用途（QtUsage）：Used in the qjpeg image plugin. Configure with -system-libjpeg or -no-libjpeg to avoid.
- 所在檔案：plugins/imageformats/qjpeg.dll、plugins/imageformats/qtiff.dll
- 授權：IJG AND BSD-3-Clause（Independent JPEG Group License and BSD 3-Clause "New" or "Revised" License）
- 授權全文：`libjpeg/LICENSE`、`libjpeg/ijg-license.txt`
- 收錄：QtUsage：qjpeg 外掛；字串：qjpeg.dll 與 qtiff.dll 有 libjpeg-turbo version 3.2.0

```
```

### LibPNG（libpng）

- 版本：1.6.58
- 用途（QtUsage）：Used in the qpng image plugin. Configure with -system-libpng or -no-libpng to avoid.
- 所在檔案：Qt6Gui.dll
- 授權：Libpng AND libpng-2.0（libpng License and PNG Reference Library version 2）
- 授權全文：`libpng/LICENSE`
- 收錄：PNG 讀寫編在 Qt6Gui.dll（QtUsage 寫 qpng 外掛，但 Qt 6 沒有獨立的 qpng 外掛）；字串：Qt6Gui.dll 有 1.6.58

```
Copyright (c) 1995-2026 The PNG Reference Library Authors
Copyright (c) 2000-2026 Cosmin Truta
Copyright (c) 1998-2018 Glenn Randers-Pehrson
Copyright (c) 1996-1997 Andreas Dilger
Copyright (c) 1995-1996 Guy Eric Schalnat, Group 42, Inc.
Copyright (c) 2000-2017 Simon-Pierre Cadieux
Copyright (c) 2000-2017 Eric S. Raymond
Copyright (c) 2000-2017 Mans Rullgard
Copyright (c) 2000-2017 Gilles Vollant
Copyright (c) 2000-2017 James Yu
Copyright (c) 2000-2017 Mandar Sahastrabuddhe
Copyright (c) 1998-2000 Tom Lane
Copyright (c) 1998-2000 Willem van Schaik
Copyright (c) 1996-1997 John Bowler
Copyright (c) 1996-1997 Kevin Bracey
Copyright (c) 1996-1997 Sam Bushell
Copyright (c) 1996-1997 Magnus Holmgren
Copyright (c) 1996-1997 Greg Roelofs
Copyright (c) 1996-1997 Tom Tanner
Copyright (c) 1995-1996 Dave Martindale
Copyright (c) 1995-1996 Paul Schmidt
Copyright (c) 1995-1996 Tim Wegner
```

### The Public Suffix List（psl-data）

- 版本：2026-05-14_08-35-31_UTC
- 用途（QtUsage）：Used in Qt Network to avoid setting "supercookies" in the cookie jar supported by Qt (by the QNetworkCookieJar class).
- 所在檔案：Qt6Network.dll
- 授權：MPL-2.0（Mozilla Public License 2.0）
- 授權全文：`psl-data/PSL-LICENSE.txt`
- 收錄：QtUsage：Qt Network 的 QNetworkCookieJar；執行：網域 .co.uk 的 cookie 被拒、.example.co.uk 被接受

```
The list was originally provided by Jo Hermans <jo.hermans@gmail.com>.
It is now maintained on github (https://github.com/publicsuffix/list).
```

### libpsl - C library to handle the Public Suffix List（libpsl）

- 版本：664f3dc85259ec65e30248a61fa1c45b7b0e4c3f
- 用途（QtUsage）：Used to compress the embedded copy of publicsuffix list and to lookup entries in it.
- 所在檔案：Qt6Network.dll
- 授權：BSD-3-Clause（BSD 3-clause "New" or "Revised" License）
- 授權全文：`libpsl/LICENSE.chromium`
- 收錄：壓縮與查詢上面那份 Public Suffix List，同在 Qt6Network.dll

```
Copyright 2014-2016 The Chromium Authors. All rights reserved.
```

### MD4（md4）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt Core (QCryptographicHash).
- 所在檔案：Qt6Core.dll
- 授權：CC0-1.0（Public Domain）
- 授權全文：`md4/CC0-1.0.txt`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QCryptographicHash）

```
Written by Alexander Peslyak - better known as Solar Designer <solar@openwall.com> - in 2001, and placed in the public domain. There's absolutely no warranty.
```

### MD4C（md4c）

- 版本：0.5.3
- 用途（QtUsage）：Optionally used in QTextDocument if configured with textmarkdownreader.
- 所在檔案：Qt6Gui.dll
- 授權：MIT（MIT License）
- 授權全文：`md4c/LICENSE.md`
- 收錄：textmarkdownreader 功能；執行：PySide6 的 QTextDocument.setMarkdown 能解析 Markdown 標題

```
Copyright © 2016-2024 Martin Mitáš
```

### MD5（md5）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt Core (QCryptographicHash).
- 所在檔案：Qt6Core.dll
- 授權：CC0-1.0（Public Domain）
- 授權全文：`md5/CC0-1.0.txt`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QCryptographicHash）

```
Written by Colin Plumb in 1993, no copyright is claimed. Ian Jackson <ian@chiark.greenend.org.uk>.
```

### PCRE2（pcre2）

- 版本：10.48
- 用途（QtUsage）：Used in Qt Core (QRegularExpression).
- 所在檔案：Qt6Core.dll
- 授權：LicenseRef-BSD-3-Clause-with-PCRE2-Binary-Like-Packages-Exception（BSD 3-clause "New" or "Revised" License with PCRE2 binary-like Packages Exception）
- 授權全文：`pcre2/LICENCE.md`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QRegularExpression）；字串：Qt6Core.dll 有 PCRE2 的錯誤訊息

```
Copyright (c) 1997-2007 University of Cambridge
Copyright (c) 2007-2024 Philip Hazel
Copyright (c) 2010-2024 Zoltan Herczeg
```

### PCRE2 - Stack-less Just-In-Time Compiler（pcre2-sljit）

- 版本：10.48
- 用途（QtUsage）：Used in Qt Core (QRegularExpression).
- 所在檔案：Qt6Core.dll
- 授權：BSD-2-Clause（BSD 2-clause "Simplified" License）
- 授權全文：`pcre2-sljit/LICENSE-SLJIT`
- 收錄（未確認是否編入）：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附；JIT 是否在 Windows x64 官方套件編入無法從二進位檔確認

```
Copyright Zoltan Herczeg
```

### Secure Hash Algorithms SHA-384 and SHA-512（rfc6234）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt Core (QCryptographicHash and QMessageAuthenticationCode)
- 所在檔案：Qt6Core.dll
- 授權：BSD-3-Clause（BSD 3-clause "New" or "Revised" License）
- 授權全文：`rfc6234/LICENSE`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QCryptographicHash、QMessageAuthenticationCode）

```
Copyright (c) 2011 IETF Trust and the persons identified as authors of the code.
```

### Secure Hash Algorithm SHA-1（sha1）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt Core (QCryptographicHash).
- 所在檔案：Qt6Core.dll
- 授權：LicenseRef-SHA1-Public-Domain（Public Domain）
- 授權全文：`sha1/LicenseRef-SHA1-Public-Domain.txt`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QCryptographicHash）

```
Copyright (C) Dominik Reichl <dominik.reichl@t-online.de>
Copyright (C) 2016 The Qt Company Ltd
```

### Secure Hash Algorithm SHA-3 - brg_endian（sha3_endian）

- 版本：1.0.0
- 用途（QtUsage）：Used in Qt Core (QCryptographicHash).
- 所在檔案：Qt6Core.dll
- 授權：BSD-2-Clause（BSD 2-clause "Simplified" License）
- 授權全文：`sha3_endian/BRG_ENDIAN_LICENSE`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QCryptographicHash）

```
Copyright (c) 1998-2013, Brian Gladman, Worcester, UK. All rights reserved.
```

### Secure Hash Algorithm SHA-3 - Keccak（sha3_keccak）

- 版本：3.2
- 用途（QtUsage）：Used in Qt Core (QCryptographicHash).
- 所在檔案：Qt6Core.dll
- 授權：CC0-1.0（Creative Commons Zero v1.0 Universal）
- 授權全文：`sha3_keccak/CC0_LICENSE`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QCryptographicHash）

```
Guido Bertoni, Joan Daemen, Michaël Peeters and Gilles Van Assche.
To the extent possible under law, the implementers have waived all copyright
and related or neighboring rights to the source code in this file.
```

### SipHash Algorithm（siphash）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt Core (QHash)
- 所在檔案：Qt6Core.dll
- 授權：CC0-1.0（Creative Commons Zero v1.0 Universal）
- 授權全文：`siphash/CC0-1.0.txt`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QHash）

```
Copyright (C) 2012-2014 Jean-Philippe Aumasson
Copyright (C) 2012-2014 Daniel J. Bernstein <djb@cr.yp.to>
Copyright (C) 2016 Intel Corporation
```

### TinyCBOR（tinycbor）

- 版本：7.0
- 用途（QtUsage）：Used for QCborStreamReader and QCborStreamWriter.
- 所在檔案：Qt6Core.dll
- 授權：MIT（MIT License）
- 授權全文：`tinycbor/LICENSE`
- 收錄：QtUsage：QCborStreamReader／QCborStreamWriter，在 Qt6Core.dll

```
Copyright (C) 2015-2025 Intel Corporation
```

### Wintab API（wintab）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in the Qt platform plugin for Windows. Configure with -no-feature-tabletevent to avoid.
- 所在檔案：plugins/platforms/qwindows.dll、plugins/platforms/qdirect2d.dll
- 授權：LicenseRef-Lcs-Telegraphics（LCS-Telegraphics License）
- 授權全文：`wintab/LicenseRef-Lcs-Telegraphics.txt`
- 收錄：QtUsage：Windows 平台外掛；字串：qwindows.dll、qdirect2d.dll 有 WTInfo

```
Copyright 1991-1998 by LCS/Telegraphics.
```

### Data Compression Library (zlib)（zlib）

- 版本：1.3.2
- 用途（QtUsage）：Optionally used in Qt Core and development tools. Configure with -system-zlib to avoid.
- 所在檔案：Qt6Core.dll
- 授權：Zlib（zlib License）
- 授權全文：`zlib/LICENSE`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附；Windows 沒有系統 zlib；字串：Qt6Core.dll 有 zlib 1.3.2 的錯誤訊息

```
(C) 1995-2026 Jean-loup Gailly and Mark Adler
```

### tl::expected（tlexpected）

- 版本：41d3e1f48d682992a2230b2a715bca38b848b269
- 用途（QtUsage）：Available as a private type in all Qt modules
- 所在檔案：Qt6Core.dll
- 授權：CC0-1.0（Creative Commons Zero v1.0 Universal）
- 授權全文：`tlexpected/CC0-1.0.txt`
- 收錄：QtUsage：所有 Qt 模組可用的私有型別（只有標頭檔）

```
To the extent possible under law, Sy Brand has waived all copyright and related or neighboring rights to the expected library. This work is published from: United Kingdom.
```

### Apache Tika MimeType Definitions（tika-mimetypes）

- 版本：c29724782854bb5a319f4a1940d0828a58ace3f9
- 用途（QtUsage）：Qt Core uses a copy of the Apache Tika MimeType Definitions if shared-mime-info isn't installed on the system.
- 所在檔案：Qt6Core.dll
- 授權：Apache-2.0（Apache License 2.0）
- 授權全文：`tika-mimetypes/Apache-2.0.txt`
- 收錄：Windows 沒有 shared-mime-info，Qt Core 內嵌這份定義；字串：Qt6Core.dll 有 tika

```
Copyright 2026 The Apache Software Foundation
```

### Unicode Character Database (UCD)（unicode-character-database）

- 版本：36
- 用途（QtUsage）：Qt Core uses data obtained from UCD files for working with characters and strings.
- 所在檔案：Qt6Core.dll
- 授權：Unicode-3.0（Unicode License Agreement - Data Files and Software (2016)）
- 授權全文：`unicode-character-database/Unicode-3.0.txt`
- 收錄：QtUsage：Qt Core 的字元與字串處理

```
Copyright (C) 1991-2025 Unicode, Inc.
```

### Unicode Common Locale Data Repository (CLDR)（unicode-cldr）

- 版本：v48.2
- 用途（QtUsage）：Used in Qt Core (QTimeZone, QLocale).
- 所在檔案：Qt6Core.dll
- 授權：Unicode-3.0（Unicode License v3）
- 授權全文：`unicode-cldr/Unicode-3.0.txt`
- 收錄：QtUsage 寫明用在 Qt Core，Qt6Core.dll 有隨附（QTimeZone、QLocale）

```
Copyright (C) 2004-2025 Unicode, Inc.
```

### OpenGL Headers（opengl-headers）

- 版本：Revision 27684
- 用途（QtUsage）：Used on Windows and Linux in the OpenGL related headers of Qt GUI.
- 所在檔案：Qt6Gui.dll
- 授權：MIT（MIT License）
- 授權全文：`opengl-headers/LICENSE.KHRONOS.txt`
- 收錄：QtUsage：Windows 與 Linux 的 Qt GUI OpenGL 標頭

```
Copyright (c) 2013-2014 The Khronos Group Inc.
```

### OpenGL ES 2 Headers（opengl-es2-headers）

- 版本：Revision 27673
- 用途（QtUsage）：Used on Windows and Linux in the OpenGL related headers of Qt GUI.
- 所在檔案：Qt6Gui.dll
- 授權：MIT（MIT License）
- 授權全文：`opengl-es2-headers/LICENSE.KHRONOS.txt`
- 收錄：QtUsage：Windows 與 Linux 的 Qt GUI OpenGL 標頭

```
Copyright (c) 2013-2014 The Khronos Group Inc.
```

### Anti-aliasing rasterizer from FreeType 2（grayraster）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt GUI.
- 所在檔案：Qt6Gui.dll
- 授權：FTL OR GPL-2.0-only（Freetype Project License or GNU General Public License v2.0 only）
- 授權全文：`grayraster/LICENSE.txt`
- 收錄：QtUsage 寫明用在 Qt GUI，Qt6Gui.dll 有隨附

```
Copyright 2000-2016 by David Turner, Robert Wilhelm, and Werner Lemberg.
```

### Smooth Scaling Algorithm（smooth-scaling-algorithm）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt Gui (QImage::transformed() functions).
- 所在檔案：Qt6Gui.dll
- 授權：BSD-2-Clause AND Imlib2（BSD 2-clause "Simplified" License and Imlib2 License）
- 授權全文：`smooth-scaling-algorithm/LICENSE.QIMAGETRANSFORM.txt`
- 收錄：QtUsage 寫明用在 Qt GUI，Qt6Gui.dll 有隨附（QImage::transformed()）

```
Copyright (C) 2004, 2005 Daniel M. Duley.
(C) Carsten Haitzler and various contributors.
(C) Willem Monsuwe <willem@stack.nl>
```

### X Server helper（xserverhelper）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt GUI (QRegion).
- 所在檔案：Qt6Gui.dll
- 授權：X11 AND HPND（X11 License and Historical Permission Notice and Disclaimer）
- 授權全文：`xserverhelper/LICENSE.XCONSORTIUM.txt`
- 收錄：QtUsage 寫明用在 Qt GUI，Qt6Gui.dll 有隨附（QRegion）

```
Copyright (c) 1987, 1988 X Consortium
Copyright 1987, 1988 by Digital Equipment Corporation, Maynard, Massachusetts.
```

### Mipmap generator for D3D12（rhi-miniengine-d3d12-mipmap）

- 版本：0aa79bad78992da0b6a8279ddb9002c1753cb849
- 用途（QtUsage）：Compute shader for mipmap generation with Direct 3D 12
- 所在檔案：Qt6Gui.dll
- 授權：MIT（MIT License）
- 授權全文：`rhi-miniengine-d3d12-mipmap/LICENSE.MiniEngine.txt`
- 收錄：QRhi 的 D3D12 後端（Windows）產生 mipmap 的著色器

```
Copyright (c) 2015 Microsoft
```

### Adobe Glyph List For New Fonts（aglfn）

- 版本：1.7
- 用途（QtUsage）：Used by PDF generator to make it easier for reader applications to resolve the original contents of rendered text.
- 所在檔案：Qt6Gui.dll
- 授權：BSD-3-Clause（BSD 3-Clause "New" or "Revised" License）
- 授權全文：`aglfn/LICENSE.AGLFN.txt`
- 收錄：Qt GUI 的 PDF 產生器（QPdfWriter）

```
Copyright 2002, 2003, 2005, 2006, 2008, 2010, 2015 Adobe Systems
```

### XSVG（xsvg）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in the Qt GUI library.
- 所在檔案：Qt6Gui.dll
- 授權：HPND-sell-variant（Historical Permission Notice and Disclaimer - sell variant）
- 授權全文：`xsvg/LICENSE.XSVG.txt`
- 收錄：QtUsage 寫明用在 Qt GUI，Qt6Gui.dll 有隨附

```
Copyright 2002 USC/Information Sciences Institute
```

### Vulkan API Registry（vulkan-xml-spec）

- 版本：1.4.308
- 用途（QtUsage）：Used to dynamically generate the sources for the QVulkan(Device)Functions classes.
- 所在檔案：Qt6Gui.dll
- 授權：Apache-2.0 OR MIT（Apache License 2.0 or MIT License）
- 授權全文：`vulkan-xml-spec/LICENSE.txt`
- 收錄：QVulkanFunctions 的原始碼由它產生，Vulkan 功能有編入（同上）

```
Copyright (c) 2015-2025 The Khronos Group Inc.
```

### WebGradients（webgradients）

- 版本：（attribution 沒寫）
- 用途（QtUsage）：Used in Qt GUI to provide presets for QGradient.
- 所在檔案：Qt6Gui.dll
- 授權：MIT（MIT License）
- 授權全文：`webgradients/LICENSE.WEBGRADIENTS.txt`
- 收錄：QtUsage 寫明用在 Qt GUI，Qt6Gui.dll 有隨附（QGradient 預設集）；字串：Qt6Gui.dll 有 WarmFlame 等名稱

```
Copyright (c) 2017 itmeo
```

### TIFF Software Distribution (libtiff)（libtiff）

- 版本：4.7.2
- 用途（QtUsage）：Used in the qtiff image plugin if no system libtiff is found.
- 所在檔案：plugins/imageformats/qtiff.dll
- 授權：libtiff（libtiff License）
- 授權全文：`libtiff/COPYRIGHT`
- 收錄：QtUsage：沒有系統 libtiff 時用在 qtiff 外掛（Windows 沒有）；字串：qtiff.dll 有 LIBTIFF

```
Copyright (c) 1988-1997 Sam Leffler
Copyright (c) 1991-1997 Silicon Graphics, Inc.
```

### WebP (libwebp)（libwebp）

- 版本：1.6.0
- 用途（QtUsage）：Used in the qwebp image plugin if no system libwebp is found.
- 所在檔案：plugins/imageformats/qwebp.dll
- 授權：BSD-3-Clause（BSD 3-clause "New" or "Revised" License）
- 授權全文：`libwebp/COPYING`
- 收錄：QtUsage：沒有系統 libwebp 時用在 qwebp 外掛（Windows 沒有）；字串：qwebp.dll 有 VP8L

```
Copyright (c) 2010, Google Inc. All rights reserved.
```

### Mesa llvmpipe（mesa-llvmpipe）

- 版本：11.2.2
- 用途（QtUsage）：Qt 官方 Windows 套件附的軟體 OpenGL（opengl32sw.dll），沒有可用的 OpenGL 2 驅動時才載入。見 https://doc.qt.io/qt-6/windows-graphics.html 與 https://doc.qt.io/qt-6/qt-attribution-llvmpipe.html
- 所在檔案：opengl32sw.dll
- 授權：MIT AND BSL-1.0
- 授權全文：`mesa-llvmpipe/license.html`、`mesa-llvmpipe/glext.h-license.txt`、`mesa-llvmpipe/c11-threads.h-license.txt`、`mesa-llvmpipe/llvmpipe-lp_screen.c-license.txt`
- 收錄：字串：opengl32sw.dll 有 Mesa 11.2.2 與 llvmpipe；Mesa 的授權說明 docs/license.html、Qt 文件列出的 Khronos 與 C11 threads 授權、llvmpipe 原始檔的授權

```
Copyright (C) 1999-2007  Brian Paul   All Rights Reserved.
Copyright (c) 2013-2015 The Khronos Group Inc.
(C) Copyright yohhoy 2012.
Copyright 2008 VMware, Inc.
```

### LLVM（llvm）

- 版本：3.6.2
- 用途（QtUsage）：靜態連結在 opengl32sw.dll 裡，供 llvmpipe 即時編譯著色器。
- 所在檔案：opengl32sw.dll
- 授權：NCSA
- 授權全文：`llvm/LICENSE.TXT`、`llvm/COPYRIGHT.regex`
- 收錄：字串：opengl32sw.dll 有 LLVM 3.6.2。COPYRIGHT.regex（LLVM Support 的 regex）是否被連結進去無法確認，一併附上

```
Copyright (c) 2003-2014 University of Illinois at Urbana-Champaign.
Copyright 1992, 1993, 1994 Henry Spencer.  All rights reserved.
Copyright (c) 1994 The Regents of the University of California.  All rights reserved.
```

## 不適用的元件（不在隨附的 Qt 檔案裡）

| Id | 名稱 | 理由 |
|---|---|---|
| extra-cmake-modules | extra-cmake-modules | 只用在建置系統 |
| kwin | KWin | 只用在建置系統 |
| android-native-style | Native Style for Android | 只用在 Android 平台外掛 |
| forkfd | forkfd | 只用在 Unix |
| android-gradle-wrapper | Gradle wrapper | Android 打包工具 |
| pixman | Pixman | 只用在 ARM NEON；隨附的是 x86-64 |
| sqlite | SQLite | Qt SQL 的 SQLite 外掛沒有隨附（QtSql 被排除） |
| dejayvu | DejaVu Fonts | 只用在 WebAssembly 平台 |
| appmenu | Wayland KDE DBus Menu Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-color-management-protocol | Wayland Color Management Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| fractional-scale-v1 | Wayland Fractional Scale Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-fullscreen-protocol | Wayland Fullscreen Shell Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-linux-dmabuf-v1 | Wayland Linux Dmabuf V1 Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-linux-dmabuf-unstable-v1 | Wayland Linux Dmabuf Unstable V1 Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-pointer-gestures-protocol | Wayland Pointer Gestures Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-pointer-warp-protocol | Wayland Pointer Warp Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| presentation-time.xml | Presentation Time Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-scaler-protocol | Wayland Scaler Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-session-management-protocol | Wayland Session Management Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-tablet-protocol | Wayland Tablet Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-text-input-unstable-v1 | Wayland Text Input Protocol v1 | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-text-input-unstable-v2 | Wayland Text Input Protocol v2 | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-text-input-unstable-v3 | Wayland Text Input Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-viewporter-protocol | Wayland Viewporter Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-protocol | Wayland Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-eglstream-controller | Wayland EGLStream Controller Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wlr-data-control-unstable-v1-protocol | Wlr Data Control Unstable V1 Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-primary-selection-protocol | Wayland Primary Selection Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-xdg-activation | Wayland xdg-activation Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-xdg-decoration-protocol | Wayland xdg-decoration Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| xdg-dialog-v1 | Wayland Dialog Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| xdg-foreign-unstable-v2 | Wayland XDG Foreign Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-xdg-output-protocol | Wayland XDG Output Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-xdg-shell-protocol | Wayland XDG Shell Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-xdg-system-bell-protocol | Wayland XDG System Bell Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| wayland-xdg-toplevel-icon-protocol | Wayland xdg-toplevel-icon Protocol | Wayland 平台外掛與 Wayland Compositor，Windows 不用 |
| xcb-xinput | XCB-XInput | 只用在 XCB（Linux）平台外掛 |
| qeventdispatcher_cf | QEventDispatcher on macOS | 只用在 macOS |
| libdbus-1-headers | libdbus-1 headers | Qt D-Bus 模組（Qt6DBus.dll）沒有隨附 |
| cocoa-platform-plugin | Cocoa Platform Plugin | macOS 平台外掛 |
| cmake-runcmake-test-modules | cmake-runcmake-test-modules | 只用在 Qt 自己的測試 |
| catch2 | Catch2 | Qt Test 模組沒有隨附 |
| cycle | Cycle | Qt Test 模組沒有隨附 |
| linuxperf | Linux Performance Events | Qt Test 模組沒有隨附 |
| valgrind | Valgrind | Qt Test 模組沒有隨附 |
| sbom-test-parent | Sbom Test Parent | Qt 自己的測試資料 |
| sbom-test-child | Sbom Test Child | Qt 自己的測試資料 |

## 隨附的 Qt 檔案與它們內含的元件

- `Qt6Core.dll`：blake2、doubleconversion、easing、md4、md5、pcre2、pcre2-sljit、rfc6234、sha1、sha3_endian、sha3_keccak、siphash、tinycbor、zlib、tlexpected、tika-mimetypes、unicode-character-database、unicode-cldr
- `Qt6Gui.dll`：freetype、freetype-zlib、freetype-bdf、freetype-pcf、harfbuzz-ng、libpng、emoji-segmenter、md4c、icc-srgb-color-profile、d3d12memoryallocator、vulkanmemoryallocator、vulkan-xml-spec、rhi-miniengine-d3d12-mipmap、opengl-headers、opengl-es2-headers、grayraster、smooth-scaling-algorithm、xserverhelper、aglfn、xsvg、webgradients
- `Qt6Widgets.dll`：沒有 attribution 列出的第三方元件
- `Qt6Network.dll`：psl-data、libpsl
- `Qt6Svg.dll`：沒有 attribution 列出的第三方元件
- `opengl32sw.dll`：mesa-llvmpipe、llvm
- `plugins/platforms/qwindows.dll`：wintab
- `plugins/platforms/qdirect2d.dll`：wintab
- `plugins/platforms/qminimal.dll`：沒有 attribution 列出的第三方元件
- `plugins/platforms/qoffscreen.dll`：沒有 attribution 列出的第三方元件
- `plugins/styles/qmodernwindowsstyle.dll`：沒有 attribution 列出的第三方元件
- `plugins/imageformats/qgif.dll`：沒有 attribution 列出的第三方元件
- `plugins/imageformats/qicns.dll`：沒有 attribution 列出的第三方元件
- `plugins/imageformats/qico.dll`：沒有 attribution 列出的第三方元件
- `plugins/imageformats/qjpeg.dll`：libjpeg
- `plugins/imageformats/qsvg.dll`：沒有 attribution 列出的第三方元件
- `plugins/imageformats/qtga.dll`：沒有 attribution 列出的第三方元件
- `plugins/imageformats/qtiff.dll`：libtiff、libjpeg
- `plugins/imageformats/qwbmp.dll`：沒有 attribution 列出的第三方元件
- `plugins/imageformats/qwebp.dll`：libwebp
- `plugins/iconengines/qsvgicon.dll`：沒有 attribution 列出的第三方元件
- `plugins/generic/qtuiotouchplugin.dll`：沒有 attribution 列出的第三方元件
- `plugins/networkinformation/qnetworklistmanager.dll`：沒有 attribution 列出的第三方元件
- `plugins/tls/qcertonlybackend.dll`：沒有 attribution 列出的第三方元件
- `plugins/tls/qopensslbackend.dll`：沒有 attribution 列出的第三方元件
- `plugins/tls/qschannelbackend.dll`：沒有 attribution 列出的第三方元件

## OpenSSL

OpenSSL：qopensslbackend.dll 只在執行時找 libssl-3-x64.dll／libcrypto-3-x64.dll。建置時 PyInstaller 會把建置機 PATH 上找到的這兩個檔一起收進來，packaging/assistant.spec 把它們排除，build_assistant.py 的內容掃描在它們出現時失敗，所以安裝包裡沒有給 Qt 用的 OpenSSL（Qt 另有 Windows 內建 Schannel 的後端 qschannelbackend.dll），不需要為 Qt 附 OpenSSL 的聲明。Python 自己的 libssl-3.dll／libcrypto-3.dll 隨 Python 散布，見 licenses/Python-LICENSE.txt。
