# The embedded VMD reader owns alignment, smoothing, masks, bonds, signal
# aggregation and HTTP. Keep its open session until a new one succeeds.
namespace eval ::viewer {
    variable session ""
    variable genomic {}
    variable single 0
}

proc ::viewer::utf8 {value} {encoding convertto utf-8 $value}

proc ::viewer::start {path trajectory} {
    variable session
    variable genomic
    variable single
    set handle [::cndb::_source open $path $trajectory]
    try {
        set info [$handle structure]
        set types {}
        set chains {}
        set ids {}
        foreach row [dict get $info sites] {
            lassign $row label number chain segid
            lappend types $label
            lappend chains "$chain:$segid"
            dict set ids [list $chain $segid] 1
        }
        set intervals [dict get $info genomic]
        # The release-pinned reader predates format reporting. Distinguish
        # unavailable metadata from both a legacy file and a missing index.
        set version ""
        set indexed ""
        if {[dict exists $info format_version]} {set version [dict get $info format_version]}
        if {[dict exists $info indexed]} {set indexed [dict get $info indexed]}
        set out [list [dict get $info frames] [utf8 [join $types \x00]] \
                     [utf8 [join $chains \x00]] [binary format w* [concat {*}$intervals]] \
                     [utf8 $version] $indexed]
    } on error {message options} {
        $handle close
        return -options $options $message
    }
    if {$session ne ""} {$session close}
    set session $handle
    set genomic $intervals
    set single [expr {[dict size $ids] == 1}]
    return $out
}

proc ::viewer::frame {pos radius mode ref} {
    variable session
    set data [$session frame $pos $radius $mode $ref]
    set values [dict get $data values]
    set next 1
    set links [lmap partners [dict get $data bonds] {
        set bonded [expr {$next in $partners}]
        incr next
        set bonded
    }]
    return [list [utf8 [dict get $data frame_id]] \
                [binary format r* [concat {*}$values]] \
                [binary format c* [lrange $links 0 end-1]]]
}

proc ::viewer::track {path chr format size} {
    variable single
    variable genomic
    if {!$single} {error "Choose a single chromosome before mapping a track."}
    if {![llength $genomic]} {error "This model has no usable genomic intervals."}
    if {$size > 0 && $format eq "peaks"} {
        set blob [::cndb::_peakdata $path $size]
        set channel [file tempfile fileName cndb.bed.gz]
        try {
            fconfigure $channel -translation binary
            puts -nonewline $channel $blob
            close $channel
            set result [::cndb::_track $fileName $chr $genomic peaks]
        } finally {
            catch {close $channel}
            file delete -- $fileName
        }
    } elseif {$size > 0 && $format eq "bigwig"} {
        set result [::cndb::_track [list $path $size] $chr $genomic bigwig]
    } elseif {$size == 0 && $format in {peaks bed bedgraph}} {
        set result [::cndb::_track $path $chr $genomic $format]
    } else {
        error "Use a local BED, peak or bedGraph file or a catalog track."
    }
    return [list [binary format c* [dict get $result levels]] \
                 [binary format q* [dict get $result signals]]]
}

proc ::viewer::request {operation args} {
    variable session
    if {$session eq "" && $operation ni {inspect open}} {error "Open a CNDB or NDB first."}
    switch -- $operation {
        inspect {return [lmap name [::cndb::_source inspect {*}$args] {utf8 $name}]}
        open    {return [start {*}$args]}
        frame   {return [frame {*}$args]}
        track   {return [track {*}$args]}
        stats {
            set data [$session stats]
            return [list [dict get $data requests] [dict get $data bytes] [dict get $data size]]
        }
        default {error "Unknown operation"}
    }
}

# One line per request, base64 for each UTF-8 field including empty strings.
# Responses start with a little-endian field count (-1 for one error string)
# followed by length-prefixed binary fields. No request text is evaluated.
proc ::viewer::serve {} {
    fconfigure stdin -translation binary
    fconfigure stdout -translation binary -buffering full
    while {[gets stdin line] >= 0} {
        if {[catch {
            set args [lmap field [split $line \t] {
                encoding convertfrom utf-8 [binary decode base64 -strict $field]
            }]
            set fields [request {*}$args]
        } message]} {
            set fields [list [utf8 $message]]
            set count -1
        } else {
            set count [llength $fields]
        }
        puts -nonewline stdout [binary format i $count]
        foreach bytes $fields {
            puts -nonewline stdout [binary format i [string length $bytes]]
            puts -nonewline stdout $bytes
        }
        flush stdout
    }
}
