#pragma once

#include <istream>
#include <string>

namespace dbc_detail {
// Stream-buffer iterators bypass the stream state and can throw on a read
// error. Use unformatted reads so both import paths can reject partial data.
inline bool readSource(std::istream &input, std::string &bytes) {
    char chunk[8192];
    bytes.clear();
    while (input.read(chunk, sizeof chunk))
        bytes.append(chunk, sizeof chunk);
    bytes.append(chunk, static_cast<size_t>(input.gcount()));
    return !input.bad() && input.eof();
}
}
