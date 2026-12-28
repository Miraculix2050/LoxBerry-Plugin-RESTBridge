#!/usr/bin/perl
use strict;
use warnings;
use LoxBerry::System;
use LoxBerry::Web;
$ENV{RESTBRIDGE_DIR} = $lbpconfigdir;
if (($ENV{REQUEST_METHOD} // 'GET') eq 'POST') {
    exec '/usr/bin/python3', "$lbpbindir/bridge.py" or die "REST Bridge: $!";
}

open my $pipe, '-|', '/usr/bin/python3', "$lbpbindir/bridge.py", 'fragment'
    or die "REST Bridge: $!";
binmode $pipe, ':raw';
my $content = do { local $/; <$pipe> };
close $pipe or die "REST Bridge: UI unavailable";
print "Cache-Control: no-store\nX-Frame-Options: SAMEORIGIN\n";
LoxBerry::Web::lbheader('REST Bridge', '', '', 'nojqm');
print $content;
LoxBerry::Web::lbfooter();
