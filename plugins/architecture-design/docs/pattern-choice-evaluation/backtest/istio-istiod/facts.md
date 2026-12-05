# Istio: control plane built as separate microservices, consolidated into one binary (istiod), 2020

## Sources
- Introducing istiod: simplifying the control plane (Craig Box, Istio blog) | https://istio.io/latest/blog/2020/istiod/ | 2020

## Context at the time of the choice
- What the system is: the control plane of a service mesh (programs the Envoy proxies) | "Istio’s control plane is, itself, a modern, cloud-native application. Thus, it was built from the start as a set of microservices." | https://istio.io/latest/blog/2020/istiod/
- Components that were split | "service discovery (Pilot), configuration (Galley), certificate generation (Citadel) and extensibility (Mixer) were all written and deployed as separate microservices." | https://istio.io/latest/blog/2020/istiod/
- A goal of the split was dogfooding the mesh | "The need for these components to communicate securely and be observable, provided opportunities for Istio to eat its own dogfood" | https://istio.io/latest/blog/2020/istiod/
- The split followed the developers' team boundaries | "The componentization done within Istio is aligned along the boundaries of the development teams who build it." | https://istio.io/latest/blog/2020/istiod/
- Who operates it: one team or person per installation | "In the vast majority of Istio installations, all the components are installed and operated by a single team or individual." | https://istio.io/latest/blog/2020/istiod/
- Language: all control-plane components in one language | "However, all of the Istio control plane components are written in Go." | https://istio.io/latest/blog/2020/istiod/
- Release cadence: everything released together | "All the components of the control plane have always been released at the same version, at the same time." | https://istio.io/latest/blog/2020/istiod/
- Load profile: one feature dominates cost | "In Istio 1.5, control plane costs are dominated by a single feature: serving the Envoy xDS APIs that program the data plane." | https://istio.io/latest/blog/2020/istiod/
- Security roles are nearly the same across components | "Multiple Istio microservices like the sidecar injector, the Envoy bootstrap, Citadel, and Pilot hold nearly equivalent permissions to change the proxy configuration." | https://istio.io/latest/blog/2020/istiod/

## What was chosen
- Separate deployable microservices for each control-plane function | "Individual Istio components like service discovery (Pilot), configuration (Galley), certificate generation (Citadel) and extensibility (Mixer) were all written and deployed as separate microservices." | https://istio.io/latest/blog/2020/istiod/

## What happened
- Reversed in Istio 1.5: one binary | "So, in Istio 1.5, we’ve changed how Istio is packaged, consolidating the control plane functionality into a single binary called istiod." | https://istio.io/latest/blog/2020/istiod/
- What was merged | "istiod unifies functionality that Pilot, Galley, Citadel and the sidecar injector previously performed, into a single binary." | https://istio.io/latest/blog/2020/istiod/
- Same code and API contracts, packaging change only | "At its heart, istiod is just a packaging and optimization change. It’s built on the same code and API contracts as the separate components" | https://istio.io/latest/blog/2020/istiod/
- Stated benefit for operators | "Installing, upgrading, and removing Istio no longer require a complicated dance of version dependencies and startup orders." | https://istio.io/latest/blog/2020/istiod/

## The organisation's stated reason
- Condition 1 for microservices in their view: services map to separate delivering teams | "Microservices are a great pattern when they map services to disparate teams that deliver them" | https://istio.io/latest/blog/2020/istiod/
- Conditions 2 and 3: independent rollout or scale worth more than orchestration cost | "when the value of independent rollout and the value of independent scale are greater than the cost of orchestration." | https://istio.io/latest/blog/2020/istiod/
- Users said so | "they told us that none of these were the case for the Istio control plane." | https://istio.io/latest/blog/2020/istiod/
- Developer convenience had cost users | "Making life simpler for the development teams had an outsized impact of the usability for the orders-of-magnitude more users." | https://istio.io/latest/blog/2020/istiod/
- Independent scaling had little value | "Every other feature has a marginal cost, which means there is very little value to having those features in separately-scalable microservices." | https://istio.io/latest/blog/2020/istiod/
- Scoped verdict | "Microservices have to be right sized, and we believe we have found the right size for Istio." | https://istio.io/latest/blog/2020/istiod/

## For the back-test
- Shape that the outcome supports: one deployable (single binary) for the control plane, keeping internal component boundaries and API contracts; a per-pod agent stays separate.
- Shape that the outcome speaks against, and the stated reason: separately deployed microservices per function; they are operated by one team per installation, always released together in one language, have nearly equal permissions, and cost is dominated by one feature, so none of the benefits of independent deployment, scaling or security isolation applied, while users paid the installation and upgrade complexity.
- Facts a reader would need to reach the supported shape from the context alone: the software is shipped to and operated by its users, not run by its developers; each installation has one operator; all components release in lockstep; one language; one dominant cost driver; components share near-identical privileges; components were split along developer-team lines.
- Facts missing from the public record that a designer would have asked for: number of developers and teams in the project at the time of the original split; how many users or installations reported the operational pain; measured startup, resource or support-ticket changes after istiod.
- How recognisable the case is once names are removed: high; Envoy, xDS, Pilot/Galley/Citadel/Mixer and "service mesh control plane" identify it at once. Removing those still leaves "control plane of an infrastructure product shipped to users", which narrows it a lot.
