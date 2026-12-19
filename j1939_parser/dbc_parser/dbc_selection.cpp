// Index ownership before validating values. Only the strict parser interprets
// selected declarations. All locations and fingerprints refer to the input.
#include "dbc_parser.h"

#include <algorithm>
#include <iostream>
#include <iterator>
#include <regex>
#include <set>
#include <sstream>
#include <stdexcept>

namespace {
struct Frame {
    size_t line;
    std::string id, name;
    std::map<std::string, std::vector<size_t>> signals;
    std::map<std::string, std::string> mux;
    bool whole = false;
    std::set<std::string> selected;
};

struct Source {
    std::string path, name, bytes;
    std::vector<std::string> lines{""}; // one-based source positions
    std::vector<size_t> headers, attributes;
    std::vector<Frame> frames;
    std::map<std::string, std::vector<size_t>> skipped;

    [[noreturn]] void fail(size_t line, const std::string &reason) const {
        throw std::invalid_argument(path + ":" + std::to_string(line) + ": " + reason);
    }

    void index(const std::string &file);
    void project(std::ostringstream &output, std::vector<size_t> &positions);
};

// Compare decimal identifiers without converting unrelated oversized numbers.
std::string number(const std::string &token) {
    if (token.empty() || token.find_first_not_of("0123456789") != std::string::npos) return "";
    const auto start = token.find_first_not_of('0');
    return start == std::string::npos ? "0" : token.substr(start);
}

void Source::index(const std::string &file) {
    path = file;
    name = path.substr(path.find_last_of("/\\") + 1);
    std::ifstream input(path, std::ios::binary);
    if (!input) fail(0, "cannot open source");
    bytes.assign(std::istreambuf_iterator<char>(input), std::istreambuf_iterator<char>());
    if (input.bad()) fail(0, "source read failed");
    std::istringstream stream(bytes);
    std::string line;
    bool symbols = false;
    size_t comment = 0;
    Frame *current = nullptr;
    const std::regex ident("[A-Za-z_][A-Za-z0-9_]*");
    const std::regex end_comment("\"[ \\t]*;[ \\t\\r]*$");
    while (std::getline(stream, line)) {
        const size_t n = lines.size();
        lines.push_back(line);
        std::istringstream tokens(line);
        std::string tag, key, label;
        tokens >> tag >> key >> label;
        if (symbols && key.empty() && std::regex_match(tag, ident)) {
            headers.push_back(n);
            continue;
        }
        if (symbols) headers.push_back(0); // terminate NS_ even if its next line is skipped
        symbols = false;
        if (comment || tag == "CM_") {
            if (!comment) {
                if (line.find('"') == std::string::npos) fail(n, "cannot identify CM_ boundary");
                comment = n;
            }
            if (std::regex_search(line, end_comment)) comment = 0;
            continue;
        }
        if (tag.empty()) continue;
        if (tag == "BO_") {
            if (!label.empty() && label.back() == ':') label.pop_back();
            if (number(key).empty() || !std::regex_match(label, ident))
                fail(n, "cannot identify BO_ owner");
            frames.emplace_back();
            current = &frames.back();
            current->line = n;
            current->id = number(key);
            current->name = label;
        } else if (tag == "SG_") {
            if (!current || !std::regex_match(key, ident)) fail(n, "cannot identify SG_ owner");
            current->signals[key].push_back(n);
            if (label != ":") current->mux[key] = label;
        } else {
            current = nullptr;
            if (tag == "VERSION" || tag == "NS_" || tag == "BS_:" || tag == "BU_:") {
                headers.push_back(n);
                symbols = tag == "NS_";
            } else if (tag == "VAL_TABLE_" || tag == "BA_DEF_" || tag == "BA_DEF_DEF_" ||
                       tag == "SGTYPE_" || tag == "SGTYPE_VAL_" || tag == "SIGTYPE_VALTYPE_") {
                // Model v1 uses inline SG_ definitions and explicit VAL_/BA_ values.
                // Any SIG_TYPE_REF_ on a selected signal will be rejected below.
                skipped[tag].push_back(n);
            } else if (tag == "BA_" && key != "\"SPN\"" && key != "\"J1939Default\"") {
                if (key.size() < 2 || key.front() != '"' || key.back() != '"')
                    fail(n, "cannot identify attribute name");
                if (key.find('"', 1) != key.size() - 1)
                    fail(n, "malformed attribute name");
                skipped[tag].push_back(n);
            } else if (tag == "VAL_" || tag == "BA_" || tag == "SIG_VALTYPE_" ||
                       tag == "SG_MUL_VAL_" || tag == "SIG_TYPE_REF_") {
                attributes.push_back(n);
            } else {
                fail(n, "cannot determine scope of " + tag);
            }
        }
    }
    if (comment) fail(comment, "unterminated CM_ comment");
}

void Source::project(std::ostringstream &out, std::vector<size_t> &positions) {
    const auto emit = [&](size_t n) {
        out << lines[n] << '\n';
        positions.push_back(n);
    };
    std::map<std::string, size_t> counts;
    std::map<std::string, Frame *> chosen;
    for (auto &frame : frames) {
        ++counts[frame.id];
        if (frame.whole || !frame.selected.empty()) chosen[frame.id] = &frame;
    }
    if (chosen.empty()) {
        std::cerr << path << ": model-v1: skipped unselected source\n";
        return;
    }
    for (auto line : headers) emit(line);
    for (auto &frame : frames) {
        if (!frame.whole && frame.selected.empty()) {
            skipped["BO_"].push_back(frame.line);
            continue;
        }
        if (counts[frame.id] != 1) fail(frame.line, "ambiguous CAN ID for " + frame.name);
        emit(frame.line);
        bool branch = false;
        for (const auto &key : frame.selected) {
            if (!frame.signals.count(key)) fail(frame.line, "missing signal " + frame.name + "." + key);
            if (frame.mux.count(key) && frame.mux.at(key) != "M") branch = true;
        }
        if (branch) {
            for (const auto &item : frame.mux) {
                if (item.second == "M") frame.selected.insert(item.first);
                else if (item.second.find('M') != std::string::npos)
                    fail(frame.line, "unsupported nested mux in " + frame.name);
            }
        }
        std::vector<size_t> included;
        for (const auto &signal : frame.signals) {
            auto &dest = frame.whole || frame.selected.count(signal.first) ? included : skipped["SG_"];
            dest.insert(dest.end(), signal.second.begin(), signal.second.end());
        }
        std::sort(included.begin(), included.end());
        for (auto n : included) emit(n);
    }
    // Resolve metadata only after every selected signal and mux dependency is known.
    for (auto n : attributes) {
        std::istringstream tokens(lines[n]);
        std::string tag, attr, scope = "SG_", id, signal;
        tokens >> tag;
        if (tag == "BA_") tokens >> attr >> scope;
        tokens >> id;
        if (number(id).empty() || (scope != "SG_" && scope != "BO_"))
            fail(n, "cannot identify " + tag + " target");
        const auto it = chosen.find(number(id));
        if (it == chosen.end()) {
            skipped[tag].push_back(n);
            continue;
        }
        if (scope == "SG_") {
            if (!(tokens >> signal) || !it->second->signals.count(signal))
                fail(n, "unresolved " + tag + " signal " + signal);
            if (!it->second->whole && !it->second->selected.count(signal)) {
                skipped[tag].push_back(n);
                continue;
            }
        }
        if (tag != "BA_" && tag != "VAL_")
            fail(n, "unsupported selected dependency " + tag + " for " + signal);
        emit(n);
    }
    for (const auto &item : skipped) {
        if (!item.second.empty())
            std::cerr << path << ':' << *std::min_element(item.second.begin(), item.second.end())
                      << ": model-v1: skipped " << item.second.size() << " out-of-scope "
                      << item.first << " declarations (first location shown)\n";
    }
}
} // namespace

bool DbcParser::parseSelectedModel(const std::vector<std::string> &paths,
                                   const std::vector<std::string> &selections) {
    if (!model_mode_ || model_failed_ || !model_sources_.empty() || selections.empty()) {
        model_failed_ = true;
        return false;
    }
    try {
        std::vector<Source> sources(paths.size());
        std::set<std::string> names;
        for (size_t i = 0; i < paths.size(); ++i) {
            sources[i].index(paths[i]);
            if (!names.insert(sources[i].name).second)
                sources[i].fail(0, "duplicate source logical name: " + sources[i].name);
        }
        const std::regex syntax("(?:([A-Za-z0-9_.-]+\\.dbc):)?([A-Za-z_][A-Za-z0-9_]*)(?:\\.([A-Za-z_][A-Za-z0-9_]*))?");
        for (const auto &selector : selections) {
            std::smatch match;
            if (!std::regex_match(selector, match, syntax))
                throw std::invalid_argument("invalid -select [source.dbc:]Message[.Signal]: " + selector);
            Frame *found = nullptr;
            for (auto &source : sources) {
                if (match[1].matched && source.name != match[1]) continue;
                for (auto &frame : source.frames) {
                    if (frame.name != match[2]) continue;
                    if (found) source.fail(frame.line, "ambiguous message for -select " + selector);
                    found = &frame;
                }
            }
            if (!found) throw std::invalid_argument("missing message for -select " + selector);
            if (match[3].matched) found->selected.insert(match[3]);
            else found->whole = true;
        }
        for (auto &source : sources) {
            std::ostringstream output;
            std::vector<size_t> positions;
            source.project(output, positions);
            if (positions.empty()) continue;
            std::istringstream lines(output.str());
            if (!parseModelSource(source.path, source.bytes, lines, &positions)) return false;
        }
        return true;
    } catch (const std::exception &e) {
        model_failed_ = true;
        std::cerr << "model-v1: " << e.what() << '\n';
        return false;
    }
}
