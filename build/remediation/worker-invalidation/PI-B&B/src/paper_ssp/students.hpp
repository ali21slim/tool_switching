#pragma once

#include "mlp.hpp"
#include <array>
#include <cstring>

namespace paper_ssp::students {
inline const std::array<std::string, 5> policies = {"pi", "svmrank", "xgboost", "extratrees", "mlp"};

class Reader {
    std::vector<char> bytes;
    std::size_t offset = 0;

    template<class UInt>
    UInt unsigned_value() {
        UInt result = 0;
        for (std::size_t i = 0; i < sizeof(UInt); ++i) {
            if (offset == bytes.size()) throw std::invalid_argument("truncated student artifact");
            result |= UInt(static_cast<unsigned char>(bytes[offset++])) << (8 * i);
        }
        return result;
    }

public:
    explicit Reader(const std::string& path) {
        std::ifstream file(path, std::ios::binary | std::ios::ate);
        if (!file) throw std::runtime_error("cannot open student artifact");
        auto length = file.tellg();
        if (length <= 0) throw std::invalid_argument("empty student artifact");
        bytes.resize(static_cast<std::size_t>(length));
        file.seekg(0);
        if (!file.read(bytes.data(), static_cast<std::streamsize>(bytes.size()))) {
            throw std::runtime_error("cannot read student artifact");
        }
    }

    std::uint32_t u32() { return unsigned_value<std::uint32_t>(); }
    std::int32_t i32() {
        auto bits = u32();
        std::int32_t value;
        std::memcpy(&value, &bits, sizeof(value));
        return value;
    }

    double real() {
        static_assert(std::numeric_limits<double>::is_iec559 && sizeof(double) == 8);
        auto bits = unsigned_value<std::uint64_t>();
        double value;
        std::memcpy(&value, &bits, sizeof(value));
        if (!std::isfinite(value)) throw std::invalid_argument("nonfinite student parameter");
        return value;
    }

    float f32() {
        static_assert(std::numeric_limits<float>::is_iec559 && sizeof(float) == 4);
        auto bits = u32();
        float value;
        std::memcpy(&value, &bits, sizeof(value));
        if (!std::isfinite(value)) throw std::invalid_argument("nonfinite student base score");
        return value;
    }

    std::string string(std::size_t n) {
        if (n > remaining()) throw std::invalid_argument("truncated student string");
        std::string result(bytes.data() + offset, n);
        offset += n;
        return result;
    }

    std::size_t remaining() const { return bytes.size() - offset; }
};

inline int select(const P& candidates, const mlp::V& scores, int pi, bool higher) {
    if (candidates.empty() || scores.size() != candidates.size()) throw std::invalid_argument("invalid student scores");
    const S unique(candidates.begin(), candidates.end());
    if (unique.size() != candidates.size() || *unique.begin() < 0 || !unique.count(pi))
        throw std::invalid_argument("invalid student candidate set");
    std::size_t best = 0;
    for (std::size_t i = 0; i < candidates.size(); ++i) {
        if (!std::isfinite(scores[i])) throw std::runtime_error("nonfinite student score");
        if ((higher ? scores[i] > scores[best] : scores[i] < scores[best]) ||
            (scores[i] == scores[best] && (candidates[i] == pi ||
                (candidates[best] != pi && candidates[i] < candidates[best])))) best = i;
    }
    return candidates[best];
}

class Predictor {
    struct Node { int feature, left, right; double value; };
    using Tree = std::vector<Node>;
    struct Layer { std::size_t inputs, outputs; mlp::V weights, bias; };
    std::vector<Tree> trees;
    std::vector<Layer> layers;
    std::array<double, 64> means{}, scales{}, linear{};
    std::size_t dimension;
    std::size_t method;
    float base = 0;

    double tree_value(const Tree& tree, const std::array<float, 64>& inputs) const {
        std::size_t index = 0;
        while (tree[index].feature >= 0) {
            const auto& node = tree[index];
            const auto value = inputs[node.feature];
            const bool left = method == 2 ? value < static_cast<float>(node.value) : value <= node.value;
            index = left ? node.left : node.right;
        }
        return tree[index].value;
    }

public:
    Predictor(const std::string& policy, const std::string& path,
              const std::vector<std::string>& features = mlp::names)
        : dimension(features.size()) {
        Reader input(path);
        const auto magic = input.string(8);
        method = input.u32();
        if (magic != std::string("SSPSTU1\0", 8) || method == 0 || method >= policies.size()
            || policies[method] != policy || dimension == 0 || dimension > means.size()
            || input.u32() != dimension) {
            throw std::invalid_argument("student artifact version, policy, or dimension mismatch");
        }
        for (const auto& name : features) {
            if (input.string(input.u32()) != name) throw std::invalid_argument("student feature order mismatch");
        }
        if (method == 1 || method == 4) {
            for (std::size_t i = 0; i < dimension; ++i) means[i] = input.real();
            for (std::size_t i = 0; i < dimension; ++i) {
                scales[i] = input.real();
                if (scales[i] <= 0) throw std::invalid_argument("nonpositive student scale");
            }
        }
        if (method == 1) {
            for (std::size_t i = 0; i < dimension; ++i) linear[i] = input.real();
        } else if (method == 4) {
            const std::array<std::size_t, 4> dims = {dimension, 64, 32, 1};
            for (std::size_t i = 1; i < dims.size(); ++i) {
                Layer layer{dims[i-1], dims[i], mlp::V(dims[i-1] * dims[i]), mlp::V(dims[i])};
                for (auto& w : layer.weights) w = input.real();
                for (auto& b : layer.bias) b = input.real();
                layers.push_back(std::move(layer));
            }
        } else {
            if (method == 2) base = input.f32();
            const auto count = input.u32();
            if (count == 0 || count > input.remaining() / 24) throw std::invalid_argument("invalid student tree count");
            trees.reserve(count);
            for (std::size_t i = 0; i < count; ++i) {
                const auto size = input.u32();
                if (size == 0 || size > input.remaining() / 20) throw std::invalid_argument("invalid student tree size");
                Tree tree;
                tree.reserve(size);
                for (std::size_t n = 0; n < size; ++n) {
                    const Node node{input.i32(), input.i32(), input.i32(), input.real()};
                    if (node.feature < -1 || node.feature >= static_cast<int>(dimension) ||
                        (node.feature >= 0 &&
                         (node.left <= static_cast<int>(n) || node.right <= static_cast<int>(n)
                          || static_cast<std::size_t>(node.left) >= size || static_cast<std::size_t>(node.right) >= size))) {
                        throw std::invalid_argument("invalid student tree edge");
                    }
                    tree.push_back(node);
                }
                trees.push_back(std::move(tree));
            }
        }
        if (input.remaining()) throw std::invalid_argument("trailing bytes in student artifact");
    }

    bool higher() const { return method == 1 || method == 4; }

    double score(const mlp::V& row) const {
        if (row.size() != dimension) throw std::invalid_argument("invalid student input dimension");
        if (std::any_of(row.begin(), row.end(), [](double x){ return !std::isfinite(x); }))
            throw std::invalid_argument("nonfinite student feature");
        if (method == 1) {
            double value = 0;
            for (std::size_t i = 0; i < dimension; ++i) value += linear[i] * ((row[i] - means[i]) / scales[i]);
            return value;
        }
        if (method == 4) {
            std::array<double, 64> active, next;
            for (std::size_t i = 0; i < dimension; ++i) active[i] = (row[i] - means[i]) / scales[i];
            for (const auto& layer : layers) {
                for (std::size_t i = 0; i < layer.outputs; ++i) {
                    double value = layer.bias[i];
                    for (std::size_t j = 0; j < layer.inputs; ++j) value += active[j] * layer.weights[i * layer.inputs + j];
                    next[i] = layer.outputs == 1 ? value : std::max(0., value);
                }
                std::copy_n(next.begin(), layer.outputs, active.begin());
            }
            return active[0];
        }
        std::array<float, 64> input;
        std::copy(row.begin(), row.end(), input.begin());
        if (method == 2) {
            float sum = base;
            for (const auto& tree : trees) sum += static_cast<float>(tree_value(tree, input));
            return sum;
        }
        double sum = 0;
        for (const auto& tree : trees) sum += tree_value(tree, input);
        return sum / trees.size();
    }

    mlp::V scores(const std::vector<mlp::V>& features) const {
        mlp::V results;
        results.reserve(features.size());
        for (const auto& row : features) results.push_back(score(row));
        return results;
    }
};

struct Accounting {
    double setup_seconds = 0, feature_seconds = 0, inference_seconds = 0;
    U64 scored_nodes = 0;
    U64 fallback_count = 0;
    std::string model_error;
    bool strict = true;

    void failure(const std::exception& error) {
        if (strict) throw;
        if (model_error.empty()) model_error = error.what();
        ++fallback_count;
    }

    template<class Operation, class Published>
    auto or_published(Operation operation, Published published) {
        try {
            return operation();
        } catch (const Limit&) {
            throw;
        } catch (const std::bad_alloc&) {
            throw;
        } catch (const std::exception& error) {
            failure(error);
            return published();
        }
    }

    void record(J& output) const {
        output["learned_fallback_count"] = fallback_count;
        output["learned_fallback_reason"] = model_error.empty() ? J() : J(model_error);
        output["learned_policy_degraded"] = fallback_count != 0;
    }

    int choose(const Predictor& predictor, const Model& model, const P& prefix) {
        if (static_cast<int>(prefix.size()) + 1 == model.in.n) return model.job(prefix);
        const auto start = depth1::Clock::now();
        const auto remaining = model.rest(prefix);
        const auto pi = model.job(prefix);
        const auto features = mlp::features(model, prefix);
        const auto mid = depth1::Clock::now();
        const auto scores = predictor.scores(features);
        const int job = select(remaining, scores, pi, predictor.higher());
        feature_seconds += std::chrono::duration<double>(mid - start).count();
        inference_seconds += depth1::seconds(mid);
        ++scored_nodes;
        return job;
    }
};
} // namespace paper_ssp::students
