#!/usr/bin/perl
use strict;
use warnings;
use LoxBerry::System;
use LoxBerry::Web;
$ENV{RESTBRIDGE_DIR} = $lbpconfigdir;
$ENV{RESTBRIDGE_LANG_DIR} = "$lbptemplatedir/lang";
if (($ENV{REQUEST_METHOD} // 'GET') eq 'POST') {
    # Keep the JSON request body available to Python.
    $ENV{RESTBRIDGE_LANG} = $ENV{HTTP_X_RESTBRIDGE_LANG} // 'de';
    exec '/usr/bin/python3', "$lbpbindir/bridge.py" or die "REST Bridge: $!";
}

$ENV{RESTBRIDGE_LANG} = LoxBerry::System::lblanguage();
open my $pipe, '-|', '/usr/bin/python3', "$lbpbindir/bridge.py", 'fragment'
    or die "REST Bridge: $!";
binmode $pipe, ':raw';
my $content = do { local $/; <$pipe> };
close $pipe or die "REST Bridge: UI unavailable";
print "Cache-Control: no-store\nX-Frame-Options: SAMEORIGIN\n";
LoxBerry::Web::lbheader('REST Bridge', '', '', 'nojqm');
print $content;
LoxBerry::Web::lbfooter();
